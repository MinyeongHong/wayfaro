"""Private comparison preparation and mocked execution; never real documents or network."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.config import settings
from app.services.matching.pipeline import MATCHING_PROMPT, PROMPT_VERSION
from evaluations import model_comparison as comparison
from evaluations.schemas import document_text


def write_inputs(root):
    root.mkdir(exist_ok=True)
    for name in {name for pair in comparison.PRIVATE_PAIRS for name in pair}:
        (root / name).write_bytes(('PRIVATE_SYNTHETIC_TEXT with Python experience.\r\n' + name).encode())


def test_exact_case_selection_and_private_text_preservation(tmp_path):
    dataset = comparison.synthetic_dataset()
    assert tuple(case.id for case in dataset.cases) == comparison.CASE_IDS
    assert len(dataset.cases) == 12
    assert sum(case.category.startswith('full_document') for case in dataset.cases) == 3
    write_inputs(tmp_path)
    private = comparison.private_dataset(tmp_path)
    assert len(private.cases) == 3 and not hasattr(private, 'synthetic_only')
    assert all(not case.expected and case.responsibilities is None for case in private.cases)
    assert '\r\n' in document_text(private.documents['nic_cv.txt'], tmp_path)


def test_private_entire_directory_ignored_and_untracked():
    root = Path(__file__).parents[2]
    for name in ['nic_cv.txt', 'reports/run.json', 'nested/anything.txt']:
        path = 'backend/evaluations/private/' + name
        assert subprocess.run(['git', 'check-ignore', '-q', path], cwd=root).returncode == 0
    assert not subprocess.check_output(['git', 'ls-files', 'backend/evaluations/private'], cwd=root)


def test_offline_and_opt_in_never_read_real_documents_or_use_external_io(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(comparison, 'PRIVATE_ROOT', tmp_path)
    def forbidden(*args, **kwargs):
        pytest.fail('Unexpected document/DB/network access')
    monkeypatch.setattr(comparison, 'private_dataset', forbidden)
    monkeypatch.setattr(comparison, 'create_engine', forbidden)
    monkeypatch.setattr(httpx.Client, 'post', forbidden)
    assert comparison.main(['--model', comparison.MODELS[0]]) == 0
    monkeypatch.delenv('RUN_GEMINI_EVALUATION', raising=False)
    assert comparison.main(['--model', comparison.MODELS[0], '--live', '--allow-private-upload']) == 2
    monkeypatch.setenv('RUN_GEMINI_EVALUATION', '1')
    assert comparison.main(['--model', comparison.MODELS[0], '--live']) == 2
    assert 'PRIVATE_SYNTHETIC_TEXT' not in capsys.readouterr().out


@pytest.mark.parametrize('model', comparison.MODELS + ('claude-haiku-5-5',))
def test_15_cases_original_engine_shared_budget_private_output(monkeypatch, tmp_path, capsys, model):
    write_inputs(tmp_path)
    monkeypatch.setattr(comparison, 'PRIVATE_ROOT', tmp_path)
    provider = 'claude' if model.startswith('claude-') else 'gemini'
    monkeypatch.setattr(settings, 'llm_provider', provider)
    monkeypatch.setenv('RUN_' + provider.upper() + '_EVALUATION', '1')
    monkeypatch.setenv('EVALUATION_DATABASE_URL', 'postgresql+psycopg://test:PRIVATE_DB@localhost/wayfaro_eval_mock')
    monkeypatch.setattr(settings, provider + '_api_key', SecretStr('PRIVATE_KEY'))
    requests, reservations = [], []
    clock = FakeClock()
    original_pacer = comparison.SpacedClient
    monkeypatch.setattr(comparison, 'SpacedClient',
                        lambda client: original_pacer(client, clock=clock.now, sleep=clock.sleep))
    monkeypatch.setattr(comparison.time, 'perf_counter', clock.now)

    class Engine:
        @contextmanager
        def connect(self):
            yield SimpleNamespace(scalar=lambda statement: 'wayfaro_eval_mock'
                if 'current_database' in str(statement) else 'call_limits')
        def dispose(self):
            pass

    class Budget:
        def __init__(self, sessions):
            pass
        def reserve(self, **kwargs):
            reservations.append(kwargs)
            return len(reservations)
        def finish(self, *args, **kwargs):
            pass

    def handler(request):
        requests.append(request)
        clock.sleep(2)  # Simulated provider latency, distinct from pacing.
        assert len(requests) == len(reservations)
        body = json.loads(request.content)
        if provider == 'claude':
            assert request.url == 'https://api.anthropic.com/v1/messages'
            assert body['system'] == MATCHING_PROMPT and body['model'] == model
            assert body['thinking'] == {'type': 'disabled'}
        else:
            assert model + ':generateContent' in str(request.url)
            assert body['systemInstruction']['parts'][0]['text'] == MATCHING_PROMPT
        # Empty extraction is sufficient here to exercise unchanged real A execution;
        # mock output is not evidence of semantic quality.
        generated = {'extraction': {'requirements': [], 'responsibilities': [],
                     'excluded_eligibility_evidence_ids': []}, 'comparison': {'assessments': []}}
        if provider == 'claude':
            return httpx.Response(200, json={'stop_reason': 'end_turn', 'content': [
                {'type': 'text', 'text': json.dumps(generated)}], 'usage': {'input_tokens': 10, 'output_tokens': 5}})
        return httpx.Response(200, json={'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
            {'text': json.dumps(generated)}]}}], 'usageMetadata': {'promptTokenCount': 10, 'candidatesTokenCount': 5}})

    monkeypatch.setattr(comparison, 'create_engine', lambda *args, **kwargs: Engine())
    monkeypatch.setattr(comparison, 'inspect', lambda engine: SimpleNamespace(get_table_names=lambda: ['llm_call_reservations']))
    monkeypatch.setattr(comparison, 'sessionmaker', lambda engine: None)
    monkeypatch.setattr(comparison, 'PostgresCallBudget', Budget)
    original_client = httpx.Client
    monkeypatch.setattr(comparison.httpx, 'Client', lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs))
    original_model = getattr(settings, provider + '_model')
    assert comparison.main(['--model', model, '--live', '--allow-private-upload']) == 0
    assert getattr(settings, provider + '_model') == original_model
    assert len(requests) == len(reservations) == 15
    files = list((tmp_path / 'reports').glob('*.json'))
    assert len(files) == 1 and files[0].stat().st_mode & 0o777 == 0o600
    report = json.loads(files[0].read_text())
    assert report['model'] == model and report['provider'] == provider
    assert report['prompt_version'] == PROMPT_VERSION == '7'
    assert report['configuration']['prompt_version'] == PROMPT_VERSION
    assert report['synthetic']['configuration']['prompt_version'] == PROMPT_VERSION
    assert report['synthetic']['prompt_versions'] == [PROMPT_VERSION]
    assert len(report['synthetic']['cases']) == 12 and len(report['private']['cases']) == 3
    assert report['operations']['http_calls'] == 15 and report['operations']['retries'] == 0
    assert report['operations']['latency_seconds'] == 30
    assert report['operations']['pacing_wait_seconds'] == 154
    assert report['operations']['wall_latency_seconds'] == 184
    cases = report['synthetic']['cases'] + report['private']['cases']
    assert all(c['operations']['latency_seconds'] == 2 for c in cases)
    assert all(c['operations']['http_requests'][0]['latency_seconds'] == 2 for c in cases)
    assert all(c['operations']['http_requests'][0]['start_interval_seconds'] == 13 for c in cases[1:])
    assert report['private']['metrics']['classification'] is None
    assert report['private']['metrics']['extraction_alignment'] is None
    assert report['synthetic']['metrics']['operations']['completion']['denominator'] == 12
    assert report['private']['metrics']['operations']['completion']['denominator'] == 3
    output = capsys.readouterr().out
    for secret in ['PRIVATE_KEY', 'PRIVATE_DB', 'PRIVATE_SYNTHETIC_TEXT']:
        assert secret not in output


def test_missing_private_input_fails_before_network(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(settings, 'llm_provider', 'gemini')
    monkeypatch.setattr(comparison, 'PRIVATE_ROOT', tmp_path)
    monkeypatch.setenv('RUN_GEMINI_EVALUATION', '1')
    monkeypatch.setattr(comparison, 'create_engine', lambda *args, **kwargs: pytest.fail('DB used'))
    assert comparison.main(['--model', comparison.MODELS[0], '--live', '--allow-private-upload']) == 2
    assert 'private_inputs' in capsys.readouterr().out


def test_symlinks_cannot_export_reports_or_import_private_inputs(tmp_path):
    root = tmp_path / 'private'
    write_inputs(root)
    outside = tmp_path / 'outside'
    outside.mkdir()
    (root / 'reports').symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        comparison.save_private_report({'model': comparison.MODELS[0]}, root)
    (root / 'nic_cv.txt').unlink()
    (root / 'nic_cv.txt').symlink_to(outside / 'cv.txt')
    with pytest.raises(ValueError):
        comparison.private_dataset(root)


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


@pytest.mark.parametrize('duration', [2, 20])
def test_pacing_applies_to_success_and_timeout_but_not_response_measurement(duration):
    clock = FakeClock()
    starts = []

    class Client:
        def post(self, *args, **kwargs):
            starts.append(clock.now())
            clock.sleep(duration)
            if len(starts) == 1:
                raise httpx.ReadTimeout('PRIVATE_TIMEOUT')
            return 'ok'

    spaced = comparison.SpacedClient(Client(), clock=clock.now, sleep=clock.sleep)
    with pytest.raises(httpx.ReadTimeout):
        spaced.post('ignored')
    assert spaced.post('ignored') == 'ok'
    assert starts[1] - starts[0] == max(13, duration)
    assert spaced.wait_seconds == max(0, 13 - duration)


def test_pacing_rechecks_early_wakeup():
    clock = FakeClock()

    class Client:
        def post(self, *args, **kwargs):
            return clock.now()

    def short_sleep(seconds):
        clock.sleep(min(5, seconds))

    spaced = comparison.SpacedClient(Client(), clock=clock.now, sleep=short_sleep)
    assert spaced.post('ignored') == 0
    assert spaced.post('ignored') == 13
