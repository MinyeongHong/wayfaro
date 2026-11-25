"""Independent PostgreSQL integration; provider requests always use MockTransport."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from app.config import settings
from app.main import app
from app.models.core import BackgroundJob, LLMCallReservation, RequestRateEvent
from app.services.llm_budget import CallBudgetError, PostgresCallBudget, cleanup_call_reservations
from app.services.matching.llm import GeminiMatchLLM
from app.services.matching.storage import now, cleanup_expired
from app.services.request_limits import cleanup_rate_events
from test_match_engine import extraction_data, comparison_data, mock_response
from test_match_postgres import create, process, BODY


def reserve(budget, output_tokens=12000):
    return budget.reserve(operation='cv_compare', model='mock-model', output_tokens=output_tokens)


def test_multiple_workers_cannot_exceed_daily_call_allowance(sessions, monkeypatch):
    monkeypatch.setattr(settings, 'llm_calls_per_day', 3)
    monkeypatch.setattr(settings, 'llm_max_in_flight', 20)
    def attempt(_):
        try:
            return reserve(PostgresCallBudget(sessions))
        except CallBudgetError as exc:
            assert exc.code == 'LLM_BUDGET_EXCEEDED'
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(value is not None for value in pool.map(attempt, range(8))) == 3
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(LLMCallReservation)) == 3


def test_in_flight_unknown_and_output_allowances_are_independent(sessions, monkeypatch):
    monkeypatch.setattr(settings, 'llm_max_in_flight', 1)
    monkeypatch.setattr(settings, 'llm_daily_output_token_budget', 24000)
    budget = PostgresCallBudget(sessions)
    first = reserve(budget)
    with pytest.raises(CallBudgetError, match='LLM_CONCURRENCY_LIMIT'):
        reserve(PostgresCallBudget(sessions))
    budget.finish(first)  # Ambiguous failure frees the local slot, never the daily allowance.
    second = reserve(budget)
    budget.finish(second, http_status=503)
    with pytest.raises(CallBudgetError, match='LLM_BUDGET_EXCEEDED'):
        reserve(budget)
    with sessions() as db:
        assert db.get(LLMCallReservation, first).state == 'unknown'
        assert db.scalar(select(func.sum(LLMCallReservation.reserved_output_tokens))) == 24000


def test_crashed_reservation_stays_charged_and_window_is_rolling(sessions, monkeypatch):
    monkeypatch.setattr(settings, 'llm_calls_per_minute', 1)
    monkeypatch.setattr(settings, 'llm_calls_per_day', 2)
    budget = PostgresCallBudget(sessions)
    first = reserve(budget)
    with pytest.raises(CallBudgetError, match='LLM_BUDGET_EXCEEDED'):
        reserve(budget)
    with sessions.begin() as db:
        db.get(LLMCallReservation, first).created_at = now(db) - timedelta(seconds=61)
    second = reserve(budget)
    budget.finish(second)
    with pytest.raises(CallBudgetError, match='LLM_BUDGET_EXCEEDED'):
        reserve(budget)
    with sessions.begin() as db:
        db.get(LLMCallReservation, first).created_at = now(db) - timedelta(hours=25)
        db.get(LLMCallReservation, second).created_at = now(db) - timedelta(seconds=61)
    assert reserve(budget)


def test_worker_retry_charges_each_stage_each_http_attempt(private_client, sessions):
    created = create(private_client)
    requests = []
    budget = PostgresCallBudget(sessions)
    def handler(request):
        requests.append(request)
        if len(requests) == 2:
            return httpx.Response(503)
        return httpx.Response(200, json=mock_response(
            extraction_data() if len(requests) in (1, 3) else comparison_data()))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        llm = GeminiMatchLLM(client, budget=budget)
        process(sessions, llm)
        with sessions.begin() as db:
            task = db.scalar(select(BackgroundJob))
            assert task.status == 'pending'
            task.run_after = now(db) - timedelta(seconds=1)
        process(sessions, llm)
    assert private_client.get(created['status_url']).json()['status'] == 'completed'
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(LLMCallReservation)) == len(requests) == 4


def test_exhaustion_blocks_http_but_not_owned_read_delete(private_client, sessions, monkeypatch):
    created = create(private_client)
    monkeypatch.setattr(settings, 'llm_calls_per_day', 1)
    budget = PostgresCallBudget(sessions)
    reserve(budget)
    def forbidden(request):
        pytest.fail('Exhausted budget reached provider')
    with httpx.Client(transport=httpx.MockTransport(forbidden)) as client:
        process(sessions, GeminiMatchLLM(client, budget=budget))
    body = private_client.get(created['status_url']).json()
    assert body['status'] == 'failed' and body['error']['code'] == 'LLM_BUDGET_EXCEEDED'
    assert private_client.delete(created['status_url'], headers={'X-CSRF-Token': created['csrf_token']}).status_code == 204
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(LLMCallReservation)) == 1


def test_request_frequency_is_separate_and_does_not_block_read_delete(private_client, sessions, monkeypatch):
    monkeypatch.setattr(settings, 'request_network_limit', 1)
    created = create(private_client)
    headers = {'X-CSRF-Token': created['csrf_token'], 'X-Forwarded-For': '198.51.100.1'}
    response = private_client.post('/api/v1/analyses', json=BODY, headers=headers)
    assert response.status_code == 429 and response.headers['retry-after'] == '60'
    assert private_client.get(created['status_url']).status_code == 200
    assert private_client.delete(created['status_url'], headers=headers).status_code == 204
    assert private_client.post('/api/v1/analyses', json=BODY, headers=headers).status_code == 429
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(LLMCallReservation)) == 0
        assert db.scalar(select(func.count()).select_from(RequestRateEvent)) == 1


def test_concurrent_api_instances_share_request_quota(private_client, sessions, monkeypatch):
    monkeypatch.setattr(settings, 'request_network_limit', 2)
    def submit(_):
        with TestClient(app) as client:
            return client.post('/api/v1/analyses', json=BODY).status_code
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(submit, range(6)))
    assert results.count(202) == 2 and results.count(429) == 4
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(BackgroundJob)) == 2


def test_session_rate_and_csrf_guard(private_client, sessions, monkeypatch):
    monkeypatch.setattr(settings, 'request_session_limit', 1)
    first = create(private_client)
    assert private_client.post('/api/v1/analyses', json=BODY).status_code == 403
    create(private_client)
    assert private_client.post('/api/v1/analyses', json=BODY,
        headers={'X-CSRF-Token': first['csrf_token']}).status_code == 429


def test_missing_secret_and_disabled_generation_leave_existing_data_accessible(private_client, monkeypatch):
    created = create(private_client)
    monkeypatch.setattr(settings, 'request_limit_secret', None)
    headers = {'X-CSRF-Token': created['csrf_token']}
    assert private_client.post('/api/v1/analyses', json=BODY, headers=headers).status_code == 503
    monkeypatch.setattr(settings, 'llm_calls_enabled', False)
    assert private_client.post('/api/v1/analyses', json=BODY, headers=headers).status_code == 503
    assert private_client.get(created['status_url']).status_code == 200
    assert private_client.delete(created['status_url'], headers=headers).status_code == 204


def test_cleanup_removes_only_old_non_content_operational_records(private_client, sessions):
    create(private_client)
    budget = PostgresCallBudget(sessions)
    old, recent = reserve(budget), reserve(budget)
    with sessions.begin() as db:
        db.get(LLMCallReservation, old).created_at = now(db) - timedelta(days=8)
        event = db.scalar(select(RequestRateEvent))
        event.created_at = now(db) - timedelta(hours=2)
    cleanup_rate_events(sessions)
    cleanup_call_reservations(sessions)
    assert cleanup_expired(sessions) == 0
    with sessions() as db:
        assert db.get(LLMCallReservation, old) is None
        assert db.get(LLMCallReservation, recent) is not None
        assert db.scalar(select(func.count()).select_from(RequestRateEvent)) == 0


def test_timeout_retries_keep_real_reservations_charged(private_client, sessions, monkeypatch):
    from app.services.matching.llm import MatchError
    from app.services.matching.schemas import Extraction
    monkeypatch.setattr(settings, 'llm_calls_per_day', 2)
    budget = PostgresCallBudget(sessions)
    calls = []
    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout('PRIVATE_PROVIDER_MESSAGE')
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        llm = GeminiMatchLLM(client, budget=budget)
        for _ in range(2):
            with pytest.raises(MatchError, match='LLM_READ_TIMEOUT'):
                llm.generate(Extraction, 'instruction', {})
        with pytest.raises(MatchError, match='LLM_BUDGET_EXCEEDED'):
            llm.generate(Extraction, 'instruction', {})
    assert len(calls) == 2
    with sessions() as db:
        rows = db.scalars(select(LLMCallReservation)).all()
        assert len(rows) == 2
        assert all(row.state == 'unknown' and row.http_status is None for row in rows)


def test_output_reservations_are_atomic_across_operations(sessions, monkeypatch):
    monkeypatch.setattr(settings, 'llm_daily_output_token_budget', 24000)
    monkeypatch.setattr(settings, 'llm_max_in_flight', 20)
    def attempt(index):
        try:
            return PostgresCallBudget(sessions).reserve(
                operation='cv_compare' if index % 2 else 'other_operation',
                model='mock-model', output_tokens=12000)
        except CallBudgetError as exc:
            assert exc.code == 'LLM_BUDGET_EXCEEDED'
            return None
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(value is not None for value in pool.map(attempt, range(6))) == 2
    with sessions() as db:
        assert db.scalar(select(func.sum(LLMCallReservation.reserved_output_tokens))) == 24000


def test_queue_admission_rollback_does_not_refund_frequency(private_client, sessions, monkeypatch):
    monkeypatch.setattr(settings, 'request_network_limit', 2)
    monkeypatch.setattr(settings, 'cv_match_session_limit', 1)
    created = create(private_client)
    headers = {'X-CSRF-Token': created['csrf_token']}
    assert private_client.post('/api/v1/analyses', json=BODY, headers=headers).status_code == 429
    monkeypatch.setattr(settings, 'cv_match_session_limit', 10)
    assert private_client.post('/api/v1/analyses', json=BODY, headers=headers).status_code == 429
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(BackgroundJob)) == 1
        # First anonymous event + network/session events of the rejected admission.
        assert db.scalar(select(func.count()).select_from(RequestRateEvent)) == 3
