"""Claude contracts via MockTransport only; no external calls or actual secrets."""
import copy
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, TypeAdapter, ValidationError

from app.api.dependencies import get_db
from app.config import Settings, settings
from app.main import app
from app.services.llm_budget import CallBudgetError
from app.services.matching.claude import ClaudeMatchLLM, _claude_schema
from app.services.matching.llm import MatchError
from app.services.matching.pipeline import MATCHING_PROMPT, run_match
from app.services.matching.providers import create_match_llm, provider_policy
from app.services.matching.schemas import AnalysisResult, MatchingSelection
from evaluations.runner import CallCounter, CountingClient, live_opt_in
from test_match_engine import CV, JD, extraction_data, comparison_data, legacy_payload, MockLLM


class Budget:
    def __init__(self):
        self.reserved, self.finished = [], []

    def reserve(self, **kwargs):
        self.reserved.append(kwargs)
        return len(self.reserved)

    def finish(self, reservation, **kwargs):
        self.finished.append((reservation, kwargs))


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, 'llm_provider', 'claude')
    monkeypatch.setattr(settings, 'claude_api_key', SecretStr('synthetic-claude-secret'))
    monkeypatch.setattr(settings, 'claude_model', 'claude-haiku-5-5')


def payload():
    return {'extraction': extraction_data(), 'comparison': comparison_data()}


def response(data=None, reason='end_turn'):
    return httpx.Response(200, json={'stop_reason': reason, 'content': [
        {'type': 'text', 'text': json.dumps(payload() if data is None else data)}],
        'usage': {'input_tokens': 100, 'output_tokens': 50, 'ignored': 'PRIVATE'}})


def test_native_structured_single_call_preserves_prompt_validation_budget_and_usage(configured):
    counter, budget, calls, checks = CallCounter(1), Budget(), [], []

    def handler(request):
        calls.append(request)
        assert len(budget.reserved) == 1 and checks == [True]
        assert request.url == 'https://api.anthropic.com/v1/messages'
        assert request.headers['x-api-key'] == 'synthetic-claude-secret'
        assert request.headers['anthropic-version'] == '2026-10-21'
        body = json.loads(request.content)
        assert body['system'] == MATCHING_PROMPT
        assert body['model'] == settings.claude_model
        assert body['thinking'] == {'type': 'disabled'}
        assert not {'temperature', 'top_p', 'top_k'}.intersection(body)
        assert body['output_config']['format'] == {'type': 'json_schema', 'schema': _claude_schema(MatchingSelection)}
        document = json.loads(body['messages'][0]['content'])
        assert document['cv_units'][0]['id'] == 'cv_0001'
        assert document['jd_units'][0]['id'] == 'jd_0001'
        return response()

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = create_match_llm(CountingClient(client, counter, 'claude'), budget=budget,
                                   before_request=lambda: checks.append(True))
        result = run_match(CV, JD, adapter)
    assert result.provider == 'claude' and result.prompt_version == '7' and result.schema_version == '2'
    assert (result.matched_count, result.unverified_count) == (1, 1)
    assert len(calls) == counter.calls == 1
    assert budget.finished == [(1, {'http_status': 200})]
    assert budget.reserved == [{'operation': 'cv_compare', 'model': 'claude-haiku-5-5',
                                'output_tokens': settings.llm_max_output_tokens}]
    assert counter.usage == [{'input_tokens': 100, 'output_tokens': 50}]
    assert 'PRIVATE' not in json.dumps(counter.requests)
    assert TypeAdapter(AnalysisResult).validate_python(result.model_dump()) == result


def test_transmission_only_schema_constraints_removed():
    original = copy.deepcopy(MatchingSelection.model_json_schema())
    transmitted = _claude_schema(MatchingSelection)
    assert MatchingSelection.model_json_schema() == original

    def compare(local, remote):
        if isinstance(local, dict):
            omitted = {'minLength', 'maxLength', 'maxItems', 'minimum', 'maximum',
                       'exclusiveMinimum', 'exclusiveMaximum', 'multipleOf'}
            if local.get('minItems') not in (None, 0, 1):
                omitted.add('minItems')
            assert set(remote) == set(local) - omitted
            for key in remote:
                compare(local[key], remote[key])
        elif isinstance(local, list):
            assert len(local) == len(remote)
            for left, right in zip(local, remote, strict=True):
                compare(left, right)
        else:
            assert local == remote
    compare(original, transmitted)


@pytest.mark.parametrize('change,code', [
    ('unknown', 'EVIDENCE_UNKNOWN_ID'), ('source', 'EVIDENCE_WRONG_SOURCE'),
    ('duplicate', 'EVIDENCE_DUPLICATE_ID'), ('count', 'EVIDENCE_COUNT_INVALID'),
    ('missing', 'MATCH_WITHOUT_EVIDENCE'), ('text_limit', 'LLM_INVALID_OUTPUT'),
])
def test_claude_cannot_bypass_local_or_evidence_validation(configured, change, code):
    data = payload()
    item = data['comparison']['assessments'][0]
    if change == 'unknown':
        item['cv_evidence_ids'] = ['cv_unknown']
    elif change == 'source':
        item['cv_evidence_ids'] = ['jd_0001']
    elif change == 'duplicate':
        item['cv_evidence_ids'] = ['cv_0001', 'cv_0001']
    elif change == 'count':
        item['cv_evidence_ids'] = ['cv_0001'] * 9
    elif change == 'missing':
        item['cv_evidence_ids'] = []
    else:
        data['extraction']['requirements'][0]['text'] = 'x' * 2001
    with httpx.Client(transport=httpx.MockTransport(lambda _: response(data))) as client:
        with pytest.raises(MatchError, match=code):
            run_match(CV, JD, ClaudeMatchLLM(client, budget=Budget()))


@pytest.mark.parametrize('status,retryable', [(400, False), (401, False), (403, False),
                                             (429, True), (503, True), (529, True), (302, False)])
def test_http_failures_safe_retry_after_and_no_hidden_retries(configured, status, retryable, caplog):
    budget, calls = Budget(), []

    def handler(request):
        calls.append(request)
        return httpx.Response(status, headers={'Retry-After': '17'}, text='PRIVATE_PROVIDER_BODY')

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(MatchError) as caught:
            run_match(CV, JD, ClaudeMatchLLM(client, budget=budget))
    error = caught.value
    assert error.code == 'LLM_HTTP_ERROR' and error.retryable is retryable
    assert error.http_status == status and error.retry_after == 17 and error.stage is None
    assert len(calls) == 1 and budget.finished == [(1, {'http_status': status})]
    for private in (CV, JD, 'synthetic-claude-secret', 'PRIVATE_PROVIDER_BODY'):
        assert private not in caplog.text + str(error) + json.dumps(error.diagnostics())


@pytest.mark.parametrize('exception,code', [(httpx.ReadTimeout, 'LLM_READ_TIMEOUT'),
                                           (httpx.ConnectTimeout, 'LLM_TIMEOUT'),
                                           (httpx.ConnectError, 'LLM_NETWORK_ERROR')])
def test_ambiguous_network_failures_remain_charged(configured, exception, code):
    budget = Budget()

    def handler(request):
        raise exception('PRIVATE_EXCEPTION', request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(MatchError, match=code) as caught:
            ClaudeMatchLLM(client, budget=budget).generate(MatchingSelection, '', {})
    assert caught.value.retryable and 'PRIVATE' not in str(caught.value)
    assert len(budget.reserved) == 1 and budget.finished == [(1, {'http_status': None})]


@pytest.mark.parametrize('reason,code', [('refusal', 'LLM_REFUSED'), ('max_tokens', 'LLM_INCOMPLETE'),
                                       ('tool_use', 'LLM_INVALID_OUTPUT'), (None, 'LLM_INVALID_OUTPUT')])
def test_stop_reasons_fail_closed(configured, reason, code):
    with httpx.Client(transport=httpx.MockTransport(lambda _: response(reason=reason))) as client:
        with pytest.raises(MatchError, match=code):
            ClaudeMatchLLM(client, budget=Budget()).generate(MatchingSelection, '', {})


@pytest.mark.parametrize('body', [[], {'content': []}, {'stop_reason': 'end_turn', 'content': None},
                                 {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'not json'}]}])
def test_malformed_provider_data_is_sanitized(configured, body):
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))) as client:
        with pytest.raises(MatchError, match='LLM_INVALID_OUTPUT'):
            ClaudeMatchLLM(client, budget=Budget()).generate(MatchingSelection, '', {})


def test_budget_denial_and_expiry_callback_block_http(configured):
    calls = []

    class Denied(Budget):
        def reserve(self, **kwargs):
            raise CallBudgetError('LLM_BUDGET_EXCEEDED')

    def expired():
        raise MatchError('CONSENT_RENEWAL_REQUIRED')

    with httpx.Client(transport=httpx.MockTransport(lambda request: calls.append(request))) as client:
        with pytest.raises(MatchError, match='LLM_BUDGET_EXCEEDED'):
            ClaudeMatchLLM(client, budget=Denied()).generate(MatchingSelection, '', {})
        budget = Budget()
        with pytest.raises(MatchError, match='CONSENT_RENEWAL_REQUIRED'):
            ClaudeMatchLLM(client, budget=budget, before_request=expired).generate(MatchingSelection, '', {})
        assert budget.finished == [(1, {'http_status': None})]
    assert not calls


def test_missing_or_invalid_configuration_never_falls_back(configured, monkeypatch):
    defaults = Settings(_env_file=None, _env_prefix='UNUSED_')
    assert defaults.llm_provider == 'claude'
    assert defaults.claude_model == 'claude-haiku-5-5'
    monkeypatch.setattr(settings, 'gemini_api_key', SecretStr('available-gemini-key'))
    monkeypatch.setattr(settings, 'claude_api_key', None)
    with pytest.raises(MatchError, match='LLM_NOT_CONFIGURED'):
        create_match_llm(budget=Budget())
    monkeypatch.setattr(settings, 'llm_provider', 'unknown')
    with pytest.raises(MatchError, match='LLM_INVALID_PROVIDER'):
        create_match_llm(budget=Budget())


def test_request_and_model_limits_checked_before_budget(configured, monkeypatch):
    budget = Budget()
    adapter = ClaudeMatchLLM(budget=budget)
    adapter.model = 'gemini-model'
    with pytest.raises(MatchError, match='LLM_INVALID_MODEL'):
        adapter.generate(MatchingSelection, '', {})
    adapter.model = 'claude-haiku-5-5'
    monkeypatch.setattr(settings, 'llm_max_request_bytes', 1)
    with pytest.raises(MatchError, match='LLM_REQUEST_TOO_LARGE'):
        adapter.generate(MatchingSelection, '', {})
    assert budget.reserved == []


def test_provider_policy_and_old_consent_rejected_before_db_write(configured):
    app.dependency_overrides[get_db] = lambda: None
    try:
        with TestClient(app) as client:
            policy = client.get('/api/v1/analyses/policy').json()
            assert policy['provider'] == 'Claude' and policy['policy_version'] == 'cv-match-claude-1'
            assert policy['consent_required'] is True
            assert 'Claude' in policy['notice'] and 'not guaranteed' in policy['provider_retention_notice']
            result = client.post('/api/v1/analyses', json={
                'cv_text': CV, 'jd_text': JD, 'consent': True, 'policy_version': 'cv-match-gemini-1'})
            assert result.status_code == 409 and result.headers['cache-control'] == 'no-store'
            assert client.post('/api/v1/analyses', json={
                'cv_text': CV, 'jd_text': JD, 'consent': False,
                'policy_version': policy['policy_version']}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_live_consent_is_provider_specific(configured, monkeypatch):
    for name in ('RUN_LLM_EVALUATION', 'RUN_CLAUDE_EVALUATION', 'RUN_GEMINI_EVALUATION'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('RUN_GEMINI_EVALUATION', '1')
    assert live_opt_in() is False
    monkeypatch.setenv('RUN_CLAUDE_EVALUATION', '1')
    assert live_opt_in() is True
    monkeypatch.delenv('RUN_CLAUDE_EVALUATION')
    monkeypatch.setenv('RUN_LLM_EVALUATION', '1')
    assert live_opt_in() is True


def test_legacy_and_current_saved_results_remain_readable(configured):
    current = run_match(CV, JD, MockLLM())
    for version in ('1', '2', '3'):
        data = legacy_payload(current, version)
        for provider in ('openai', 'gemini'):
            assert TypeAdapter(AnalysisResult).validate_python({**data, 'provider': provider})
        with pytest.raises(ValidationError):
            TypeAdapter(AnalysisResult).validate_python({**data, 'provider': 'claude'})
    for version in ('4', '5', '6', '7'):
        for provider in ('gemini', 'claude'):
            parsed = TypeAdapter(AnalysisResult).validate_python({**current.model_dump(),
                                                                'prompt_version': version, 'provider': provider})
            assert parsed.prompt_version == version
    assert provider_policy()['provider'] == 'Claude'


def test_only_final_text_is_parsed_not_thinking(configured):
    body = {'stop_reason': 'end_turn', 'content': [
        {'type': 'thinking', 'thinking': 'PRIVATE_THINKING'},
        {'type': 'text', 'text': json.dumps(payload())}]}
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))) as client:
        parsed = ClaudeMatchLLM(client, budget=Budget()).generate(MatchingSelection, '', {})
    assert parsed == MatchingSelection.model_validate(payload())


def test_claude_uses_existing_evaluation_and_report_paths(configured):
    from evaluations.runner import run_case
    from evaluations.schemas import load_dataset
    from evaluations.reporting import make_report
    from test_evaluation import AtomicLLM
    dataset = load_dataset()
    case = next(item for item in dataset.cases if item.id == 'E01')
    budget, counter = Budget(), CallCounter(1)

    def handler(request):
        document = json.loads(json.loads(request.content)['messages'][0]['content'])
        return response(AtomicLLM().generate(MatchingSelection, '', document))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = create_match_llm(CountingClient(client, counter, 'claude'), budget=budget)
        record = run_case(case, dataset, adapter, counter, max_attempts=1)
    assert record['failure'] is None
    assert record['actual']['prompt_version'] == '7'
    assert record['operations']['http_calls'] == 1 and record['operations']['retries'] == 0
    report = make_report(dataset, [record], {'provider': 'claude'}, adapter.model)
    assert report['configuration']['provider'] == 'claude' and report['model'] == 'claude-haiku-5-5'
    assert report['metrics']['operations']['http_calls'] == 1
    assert 'synthetic-claude-secret' not in json.dumps(report)
