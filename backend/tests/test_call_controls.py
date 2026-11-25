"""Deterministic adapter/accounting boundaries; no network or database required."""
import logging
from types import SimpleNamespace
import httpx
import pytest
from pydantic import SecretStr
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app
from app.services.llm_budget import CallBudgetError, PostgresCallBudget
from app.services.matching.llm import GeminiMatchLLM, MatchError
from app.services.matching.schemas import Extraction
from app.services.operational_logging import SuppressRawAccess
from app.services.request_limits import network_subject, subject_hash
from test_match_engine import StubCallBudget, extraction_data, mock_response


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(settings, 'gemini_api_key', SecretStr('synthetic-secret'))
    monkeypatch.setattr(settings, 'gemini_model', 'mock-model')


@pytest.mark.parametrize('failure', ['timeout', 'http', 'invalid', 'success'])
def test_every_http_attempt_is_reserved_before_send_and_never_refunded(provider, failure):
    budget = StubCallBudget()
    calls = []
    def handler(request):
        assert len(budget.reservations) == len(calls) + 1
        calls.append(request)
        if failure == 'timeout':
            raise httpx.ReadTimeout('PRIVATE_BODY KEY')
        if failure == 'http':
            return httpx.Response(503, text='PRIVATE_BODY KEY')
        if failure == 'invalid':
            return httpx.Response(200, json={'PRIVATE_BODY': 'KEY'})
        return httpx.Response(200, json=mock_response(extraction_data()))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        llm = GeminiMatchLLM(client, budget=budget)
        for _ in range(2):
            if failure == 'success':
                llm.generate(Extraction, 'instruction', {})
            else:
                with pytest.raises(MatchError):
                    llm.generate(Extraction, 'instruction', {})
    assert len(calls) == len(budget.reservations) == len(budget.completions) == 2
    assert all(item['output_tokens'] == 12000 for item in budget.reservations)
    assert budget.completions[0][1]['http_status'] == (None if failure == 'timeout' else 503 if failure == 'http' else 200)


def test_budget_failure_prevents_network_and_contains_only_safe_code(provider):
    class Denied(StubCallBudget):
        def reserve(self, **values):
            raise CallBudgetError('LLM_BUDGET_EXCEEDED')
    def forbidden(request):
        pytest.fail('Budget-exhausted call reached HTTP')
    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        with pytest.raises(MatchError, match='LLM_BUDGET_EXCEEDED') as caught:
            GeminiMatchLLM(client, budget=Denied()).generate(Extraction, 'PRIVATE', {})
    assert not caught.value.retryable


def test_accounting_completion_failure_does_not_resend_or_leak(provider, caplog):
    class Unavailable(StubCallBudget):
        def finish(self, *args, **kwargs):
            raise RuntimeError('PRIVATE_ACCOUNTING_BODY')
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=mock_response(extraction_data()))
    with caplog.at_level(logging.WARNING), httpx.Client(transport=httpx.MockTransport(handler)) as client:
        GeminiMatchLLM(client, budget=Unavailable()).generate(Extraction, 'instruction', {})
    assert len(calls) == 1
    assert 'PRIVATE_ACCOUNTING_BODY' not in caplog.text
    assert 'completion unavailable' in caplog.text


def test_liveness_is_rechecked_after_budget_reservation(provider):
    budget = StubCallBudget()
    def stopped():
        assert len(budget.reservations) == 1
        raise RuntimeError('cancelled')
    def forbidden(request):
        pytest.fail('Revoked analysis reached HTTP')
    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        with pytest.raises(RuntimeError, match='cancelled'):
            GeminiMatchLLM(client, budget=budget, before_request=stopped).generate(Extraction, 'instruction', {})
    assert budget.completions == [(1, {'http_status': None})]


def test_request_payload_cap_prevents_reservation_and_http(provider, monkeypatch):
    monkeypatch.setattr(settings, 'llm_max_request_bytes', 1000)
    budget = StubCallBudget()
    with pytest.raises(MatchError, match='LLM_REQUEST_TOO_LARGE'):
        GeminiMatchLLM(budget=budget).generate(Extraction, 'x' * 2000, {})
    assert budget.reservations == []


def test_switch_blocks_reservations_without_database_and_allows_policy_reads(monkeypatch):
    monkeypatch.setattr(settings, 'llm_calls_enabled', False)
    with pytest.raises(CallBudgetError, match='LLM_CALLS_DISABLED'):
        PostgresCallBudget().reserve(operation='cv_compare', model='mock', output_tokens=12)
    assert TestClient(app).get('/api/v1/analyses/policy').status_code == 200


def test_network_hash_ignores_spoofed_headers_and_coalesces_ipv6(monkeypatch):
    monkeypatch.setattr(settings, 'request_limit_secret', SecretStr('test-request-secret-32-characters-minimum'))
    request = SimpleNamespace(client=SimpleNamespace(host='2001:db8::1'), headers={'x-forwarded-for': '1.2.3.4'})
    first = network_subject(request)
    request.client.host = '2001:db8::abcd'
    assert network_subject(request) == first
    assert first != subject_hash('session', '2001:db8::/64')
    assert len(first) == 64 and '2001' not in first
    monkeypatch.setattr(settings, 'request_limit_secret', None)
    with pytest.raises(HTTPException) as caught:
        network_subject(request)
    assert caught.value.status_code == 503


def test_operational_log_uses_templates_not_paths_cookies_or_input(caplog):
    with caplog.at_level(logging.INFO, logger='uvicorn.error.wayfaro'):
        TestClient(app).get('/api/v1/analyses/PRIVATE_ANALYSIS_ID?cv=PRIVATE_CV', headers={'Cookie': 'PRIVATE_COOKIE'})
    logs = '\n'.join(record.getMessage() for record in caplog.records if record.name == 'uvicorn.error.wayfaro')
    assert '/api/v1/analyses/{analysis_id}' in logs
    assert all(value not in logs for value in ['PRIVATE_ANALYSIS_ID', 'PRIVATE_CV', 'PRIVATE_COOKIE'])
    assert SuppressRawAccess().filter(logging.LogRecord('uvicorn.access', logging.INFO, '', 0, 'PRIVATE_URL', (), None)) is False


def test_budget_database_failure_is_sanitized_and_fail_closed():
    class BrokenSessions:
        def begin(self):
            raise RuntimeError('PRIVATE_DATABASE_PARAMETERS')
    with pytest.raises(CallBudgetError) as caught:
        PostgresCallBudget(BrokenSessions()).reserve(operation='cv_compare', model='mock-model', output_tokens=12)
    assert str(caught.value) == 'LLM_BUDGET_UNAVAILABLE'


def test_rate_database_failure_is_sanitized(monkeypatch):
    from app.services.request_limits import enforce_request_limit
    monkeypatch.setattr(settings, 'request_limit_secret', SecretStr('test-request-secret-32-characters-minimum'))
    request = SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'))
    with pytest.raises(HTTPException) as caught:
        enforce_request_limit(object(), request, None)
    assert caught.value.status_code == 503
    assert caught.value.detail == 'Request limiting is unavailable'


def test_new_generation_switch_does_not_enqueue(monkeypatch):
    monkeypatch.setattr(settings, 'llm_calls_enabled', False)
    from app.api.dependencies import get_db
    def no_database():
        yield None
    app.dependency_overrides[get_db] = no_database
    try:
        response = TestClient(app).post('/api/v1/analyses', json={
            'cv_text': 'Synthetic Python experience for testing only.',
            'jd_text': 'Required: synthetic Python experience for testing.',
            'consent': True, 'policy_version': 'cv-match-gemini-1'})
        assert response.status_code == 503
    finally:
        app.dependency_overrides.pop(get_db, None)
