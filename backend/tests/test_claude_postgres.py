"""Dedicated PostgreSQL only. Every provider call is synthetic MockTransport."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import uuid

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.config import settings
from app.models.core import BackgroundJob, LLMCallReservation
from app.services.llm_budget import PostgresCallBudget
from app.services.matching.claude import ClaudeMatchLLM
from app.services.matching.llm import GeminiMatchLLM, MatchError
from app.services.matching.schemas import MatchingSelection
from app.services.matching.storage import now
from app.workers import runner
from test_claude import response
from test_match_engine import MockLLM, mock_response
from test_match_postgres import BODY, process


def configure(monkeypatch, provider='claude'):
    monkeypatch.setattr(settings, 'llm_provider', provider)
    monkeypatch.setattr(settings, 'claude_api_key', SecretStr('synthetic-secret'))
    monkeypatch.setattr(settings, 'claude_model', 'claude-haiku-5-5')


def create(client):
    policy = client.get('/api/v1/analyses/policy').json()
    result = client.post('/api/v1/analyses', json={**BODY, 'policy_version': policy['policy_version']})
    assert result.status_code == 202
    return result.json()


def test_claude_roundtrip_keeps_csrf_ownership_and_deletion(private_client, sessions, monkeypatch):
    configure(monkeypatch)
    created = create(private_client)
    with httpx.Client(transport=httpx.MockTransport(lambda _: response())) as client:
        process(sessions, ClaudeMatchLLM(client, budget=PostgresCallBudget(sessions)))
    result = private_client.get(created['status_url']).json()
    assert result['status'] == 'completed' and result['result']['provider'] == 'claude'
    assert result['result']['prompt_version'] == '7'
    # Retrieval/deletion do not depend on available keys or the active provider.
    monkeypatch.setattr(settings, 'claude_api_key', None)
    monkeypatch.setattr(settings, 'llm_provider', 'invalid')
    assert private_client.get(created['status_url']).status_code == 200
    assert private_client.delete(created['status_url']).status_code == 403
    assert private_client.delete(created['status_url'], headers={
        'X-CSRF-Token': created['csrf_token']}).status_code == 204
    assert private_client.get(created['status_url']).status_code == 404
    with sessions() as db:
        rows = db.scalars(select(LLMCallReservation)).all()
        assert len(rows) == 1 and rows[0].model == 'claude-haiku-5-5' and rows[0].state == 'responded'


@pytest.mark.parametrize('original,replacement', [('gemini', 'claude'), ('claude', 'gemini')])
def test_provider_switch_never_uses_old_consent(private_client, sessions, monkeypatch, original, replacement):
    configure(monkeypatch, original)
    created = create(private_client)
    configure(monkeypatch, replacement)
    llm = MockLLM()
    llm.provider = replacement
    task = runner.claim_task(sessions)
    runner.process_task(*task, session_factory=sessions, match_llm=llm)
    assert llm.calls == []
    status = private_client.get(created['status_url']).json()
    assert status['status'] == 'failed' and status['error']['code'] == 'CONSENT_RENEWAL_REQUIRED'
    assert status['result'] is None
    assert private_client.delete(created['status_url'], headers={
        'X-CSRF-Token': created['csrf_token']}).status_code == 204


def test_claude_worker_retries_reserve_each_attempt_without_refund(private_client, sessions, monkeypatch):
    configure(monkeypatch)
    created, calls = create(private_client), []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(529, headers={'Retry-After': '17'}, text='PRIVATE')
        if len(calls) == 2:
            raise httpx.ReadTimeout('PRIVATE', request=request)
        return response()

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = ClaudeMatchLLM(client, budget=PostgresCallBudget(sessions))
        for attempt in range(1, 4):
            process(sessions, adapter)
            with sessions.begin() as db:
                task = db.get(BackgroundJob, uuid.UUID(created['task_id']))
                assert task.attempts == attempt
                assert task.status == ('pending' if attempt < 3 else 'completed')
                if attempt < 3:
                    assert task.run_after > now(db)
                    task.run_after = now(db) - timedelta(seconds=1)
    with sessions() as db:
        rows = db.scalars(select(LLMCallReservation)).all()
        assert len(rows) == len(calls) == 3
        assert sorted(row.state for row in rows) == ['responded', 'responded', 'unknown']


def test_shared_budget_is_atomic_across_gemini_and_claude(private_client, sessions, monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(settings, 'llm_calls_per_day', 1)
    calls = []

    def handler(request):
        calls.append(request)
        return (response() if request.url.host == 'api.anthropic.com' else
                httpx.Response(200, json=mock_response({'extraction': {'requirements': [],
                    'responsibilities': [], 'excluded_eligibility_evidence_ids': []},
                    'comparison': {'assessments': []}})))

    def attempt(index):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            adapter = (ClaudeMatchLLM if index % 2 else GeminiMatchLLM)(
                client, budget=PostgresCallBudget(sessions))
            try:
                adapter.generate(MatchingSelection, '', {})
                return True
            except MatchError as error:
                assert error.code == 'LLM_BUDGET_EXCEEDED'
                return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(attempt, range(6))) == len(calls) == 1
    with sessions() as db:
        assert len(db.scalars(select(LLMCallReservation)).all()) == 1


def test_provider_consent_rechecked_after_budget_before_http(private_client, sessions, monkeypatch):
    from app.services.matching import worker
    configure(monkeypatch)
    created, calls = create(private_client), []

    class SwitchingBudget(PostgresCallBudget):
        def reserve(self, **kwargs):
            reservation = super().reserve(**kwargs)
            monkeypatch.setattr(settings, 'llm_provider', 'gemini')
            return reservation

    with httpx.Client(transport=httpx.MockTransport(lambda request: calls.append(request))) as client:
        def factory(**kwargs):
            return ClaudeMatchLLM(client, budget=SwitchingBudget(sessions),
                                  before_request=kwargs['before_request'])
        monkeypatch.setattr(worker, 'create_match_llm', factory)
        task = runner.claim_task(sessions)
        runner.process_task(*task, session_factory=sessions)
    assert calls == []
    result = private_client.get(created['status_url']).json()
    assert result['status'] == 'failed' and result['error']['code'] == 'CONSENT_RENEWAL_REQUIRED'
    with sessions() as db:
        rows = db.scalars(select(LLMCallReservation)).all()
        assert len(rows) == 1 and rows[0].state == 'unknown'
