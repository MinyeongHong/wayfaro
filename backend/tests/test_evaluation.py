"""Offline evaluation contracts: synthetic inputs and mock HTTP only."""
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr, TypeAdapter

from app.config import settings
from app.services.matching.evidence_units import build_units
from app.services.matching.llm import GeminiMatchLLM, MatchError
from app.services.matching.schemas import MatchingSelection, AnalysisResult
from evaluations.schemas import FIXTURES, Expected, document_text, fixture_file, load_dataset
from evaluations.evaluator import align_requirements, classification, evaluate, metric
from evaluations.reporting import console_summary, make_report, write_report
from evaluations.runner import (CallCounter, CountingClient, main, run_case,
                                safe_failure, select_cases, validate_live_database)


class AtomicLLM:
    """Select the given source IDs, with explicitly configured mock classification."""
    provider = 'gemini'
    model = 'mock-model'

    def __init__(self, status='MATCHED', ids=None):
        self.status, self.ids = status, ids

    def generate(self, schema, instruction, document):
        assert schema is MatchingSelection
        return {'extraction': {'requirements': [{'id': 'generated-arbitrary-id', 'text': 'Paraphrased mock requirement',
            'importance': 'UNSPECIFIED', 'jd_evidence_ids': [unit['id'] for unit in document['jd_units']]}],
            'responsibilities': [], 'excluded_eligibility_evidence_ids': []},
            'comparison': {'assessments': [{'requirement_id': 'generated-arbitrary-id', 'status': self.status, 'cv_evidence_ids': self.ids if self.ids is not None else
            [unit['id'] for unit in document['cv_units'][:1]]}]}}



def atomic(dataset, identifier='E01'):
    return next(case for case in dataset.cases if case.id == identifier)


def test_dataset_counts_and_original_atomic_conversion():
    dataset = load_dataset()
    assert len(dataset.cases) == 23
    assert sum(len(case.expected) for case in dataset.cases) == 56
    original = (FIXTURES / 'atomic/atomic_cases.txt').read_text()
    assert {case.id for case in dataset.cases if case.id.startswith('E')} == {f'E{i:02}' for i in range(1, 21)}
    for case in dataset.cases:
        if case.id.startswith('E'):
            assert document_text(dataset.documents[case.cv], FIXTURES) in original
            assert document_text(dataset.documents[case.jd], FIXTURES) in original
            assert 'Expected: ' + case.expected[0].expected_status in original
    assert atomic(dataset, 'E03').jd == atomic(dataset, 'E04').jd
    originals = json.loads((FIXTURES / 'expected/ai_fullstack.json').read_text())
    for name in ('ai_fullstack_en', 'ai_fullstack_ko'):
        case = next(case for case in dataset.cases if case.id == name)
        assert [item.expected_status for item in case.expected] == [item['expected_status'] for item in originals]


def test_fixture_paths_and_anchors_fail_closed(tmp_path):
    with pytest.raises(ValueError):
        fixture_file(FIXTURES, '../runner.py')
    from evaluations.schemas import unique_span
    for source, quote in [('same same', 'same'), ('one', 'missing'), ('one', '')]:
        with pytest.raises(ValueError):
            unique_span(source, quote)
    source = json.loads((FIXTURES / 'dataset.json').read_text())
    source['includes'] = []
    source['cases'][0]['cv'] = 'missing'
    (tmp_path / 'dataset.json').write_text(json.dumps(source))
    with pytest.raises(ValueError, match='Unknown document'):
        load_dataset(tmp_path)


def test_metrics_include_denominators_and_zero_is_na():
    assert metric(0, 0)['value'] is None
    result = classification({'TP': 3, 'TN': 2, 'FP': 1, 'FN': 2})
    assert result['accuracy'] == metric(5, 8)
    assert result['precision'] == metric(3, 4)
    assert result['recall'] == metric(3, 5)
    assert result['f1'] == metric(6, 9)
    assert classification({})['f1']['value'] is None


def req(text, quote, jd, identifier='id', importance='REQUIRED'):
    start = jd.index(quote)
    return SimpleNamespace(id=identifier, text=text, importance=importance,
        jd_evidence=[SimpleNamespace(start=start, end=start + len(quote), quote=quote)])


def expectation(identifier, quote):
    return Expected(id=identifier, requirement='Different expected wording', expected_status='MATCHED', jd_quotes=[quote])


def test_alignment_uses_jd_source_not_generated_ids_or_language():
    jd = 'Python 개발 경험.\nSQL 실무 경험.'
    expected = [expectation('gold-one', 'Python 개발 경험.'), expectation('gold-two', 'SQL 실무 경험.')]
    actual = [req('SQL database development', 'SQL 실무 경험.', jd, 'random-7'),
              req('Python experience', 'Python 개발 경험.', jd, 'random-9')]
    assert align_requirements(expected, actual, jd)['aligned'] == {1: 0, 0: 1}


def test_merged_split_partial_and_added_requirements_are_not_forced_into_labels():
    jd = 'Python experience. SQL experience. Additional responsibility.'
    expected = [expectation('a', 'Python experience.'), expectation('b', 'SQL experience.')]
    merged = align_requirements(expected, [req('merged', jd, jd)], jd)
    assert not merged['aligned'] and len(merged['ambiguous']) == 1
    split = align_requirements(expected, [req('a', 'Python experience.', jd), req('b', 'Python experience.', jd)], jd)
    assert not split['aligned'] and split['missing'] == ['b']
    partial = align_requirements(expected, [req('a', 'Python', jd)], jd)
    assert not partial['aligned'] and partial['ambiguous']
    added = align_requirements(expected, [req('outside', 'Additional responsibility.', jd)], jd)
    assert added['unaligned_actual'] == [0] and added['missing'] == ['a', 'b']


@pytest.mark.parametrize('identifier,status,label', [('E01', 'MATCHED', 'TP'), ('E01', 'UNVERIFIED', 'FN'),
    ('E02', 'MATCHED', 'FP'), ('E02', 'UNVERIFIED', 'TN')])
def test_mock_pipeline_classification_labels(identifier, status, label):
    dataset = load_dataset()
    record = run_case(atomic(dataset, identifier), dataset, AtomicLLM(status), CallCounter(2))
    assert record['evaluation']['classification_counts'] == {label: 1}
    assert record['operations']['http_calls'] == 0
    assert record['evaluation']['manual_review']


def test_primary_weak_related_and_empty_evidence_metrics():
    dataset = load_dataset()
    case = atomic(dataset, 'E11')
    cv = document_text(dataset.documents[case.cv], FIXTURES)
    units = build_units(cv, 'cv')
    primary = [unit.id for unit in units if case.expected[0].primary_quotes[0] in unit.quote]
    weak = [unit.id for unit in units if case.expected[0].weak_quotes[0] in unit.quote]
    good = run_case(case, dataset, AtomicLLM(ids=primary), CallCounter(2))['evaluation']['evidence_counts']
    bad = run_case(case, dataset, AtomicLLM(ids=weak), CallCounter(2))['evaluation']['evidence_counts']
    assert good['primary_selected'] == 1 and good['weak_only'] == 0
    assert bad['primary_selected'] == 0 and bad['weak_only'] == 1
    empty = run_case(atomic(dataset, 'E19'), dataset, AtomicLLM('UNVERIFIED', []), CallCounter(2))
    assert empty['evaluation']['evidence_counts']['empty_correct'] == 1
    related = run_case(atomic(dataset, 'E20'), dataset, AtomicLLM('UNVERIFIED'), CallCounter(2))
    assert related['evaluation']['evidence_counts']['related_selected'] == 1


def test_independent_range_check_excludes_invalid_evidence_from_classification():
    from app.services.matching.pipeline import run_match
    dataset = load_dataset()
    case = atomic(dataset)
    cv = document_text(dataset.documents[case.cv], FIXTURES)
    jd = document_text(dataset.documents[case.jd], FIXTURES)
    result = run_match(cv, jd, AtomicLLM())
    result.assessments[0].cv_evidence[0].quote = 'Wrong quote'
    evaluation = evaluate(case, result, cv, jd)
    assert evaluation['evidence_counts']['range_valid'] < evaluation['evidence_counts']['range_total']
    assert not evaluation['classification_counts']


def test_safe_provider_failure_does_not_pollute_classification_or_report(tmp_path):
    dataset = load_dataset()

    class Broken:
        def generate(self, *args):
            raise RuntimeError('PRIVATE_API_KEY_AND_RAW_PROVIDER_BODY')

    record = run_case(atomic(dataset), dataset, Broken(), CallCounter(2))
    assert record['failure']['kind'] == 'internal' and record['evaluation'] is None
    report = make_report(dataset, [record], {'mode': 'mock'}, 'mock-model')
    destination = tmp_path / 'report.json'
    write_report(report, destination)
    text = destination.read_text()
    assert 'PRIVATE_API_KEY' not in text and 'raw_provider' not in text
    assert json.loads(text)['metrics']['classification']['accuracy']['value'] is None
    assert 'N/A' in console_summary(report)
    assert report['metrics']['operations']['completion'] == metric(0, 1)
    for code, kind in [('LLM_HTTP_ERROR', 'provider'), ('EVIDENCE_UNKNOWN_ID', 'evidence_validation'),
                       ('ASSESSMENT_COVERAGE', 'requirement_structure'), ('EVALUATION_CALL_LIMIT', 'call_limit')]:
        assert safe_failure(MatchError(code))['kind'] == kind
    assert safe_failure(MatchError('SECRET_CUSTOM_ERROR'))['code'] == 'EVALUATION_INTERNAL_ERROR'


def test_retries_count_real_http_attempts_use_backoff_and_keep_budget(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("mock-key"))
    monkeypatch.setattr(settings, "gemini_model", "mock-model")
    # A real adapter with MockTransport exercises reserve -> HTTP -> retry, no network.
    dataset = load_dataset()
    case = atomic(dataset)
    counter = CallCounter(4)
    calls, reservations, finishes, sleeps = [], [], [], []

    class Budget:
        def reserve(self, **kwargs):
            reservations.append(kwargs)
            return len(reservations)

        def finish(self, identifier, **kwargs):
            finishes.append((identifier, kwargs))

    def handler(request):
        calls.append(request)
        assert len(reservations) == len(calls)
        if len(calls) == 1:
            return httpx.Response(503, headers={'Retry-After': '9'}, text='PRIVATE_PROVIDER_BODY')
        document = json.loads(request.content)['contents'][0]['parts'][0]['text']
        document = json.loads(document)
        payload = AtomicLLM().generate(MatchingSelection, '', document)
        return httpx.Response(200, json={'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
            {'text': json.dumps(payload)}]}}], 'usageMetadata': {'totalTokenCount': 10, 'ignored': 'SECRET'}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = GeminiMatchLLM(CountingClient(client, counter), budget=Budget())
        record = run_case(case, dataset, adapter, counter, max_attempts=2, sleep=sleeps.append)
    assert record['failure'] is None
    assert record['operations']['http_calls'] == 2 and len(reservations) == 2
    assert record['operations']['retries'] == 1 and sleeps == [9]
    assert len(finishes) == 2 and len(record['operations']['token_usage']) == 1


def test_http_cap_counts_timeout_and_blocks_further_network():
    counter = CallCounter(1)
    requests = []

    def handler(request):
        requests.append(request)
        raise httpx.ReadTimeout('PRIVATE', request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        wrapped = CountingClient(client, counter)
        with pytest.raises(httpx.ReadTimeout):
            wrapped.post('https://example.test')
        with pytest.raises(MatchError, match='EVALUATION_CALL_LIMIT'):
            wrapped.post('https://example.test')
    assert len(requests) == counter.calls == 1


def test_live_opt_in_and_case_limits_do_not_touch_database_or_network(monkeypatch, capsys):
    monkeypatch.delenv('RUN_GEMINI_EVALUATION', raising=False)
    assert main(['--live', '--case-id', 'E01']) == 2
    assert 'Evaluation stopped' in capsys.readouterr().out
    dataset = load_dataset()
    assert [case.id for case in select_cases(dataset, ['E01'], [], 1)] == ['E01']
    for ids, categories, maximum in [([], [], 3), (['missing'], [], 1), ([], ['missing'], 1)]:
        with pytest.raises(ValueError):
            select_cases(dataset, ids, categories, maximum)


def test_live_database_requires_distinct_explicit_evaluation_database():
    assert validate_live_database('postgresql+psycopg://test:secret@localhost/wayfaro_eval_synthetic').database == 'wayfaro_eval_synthetic'
    for url in [None, settings.database_url, 'sqlite:///wayfaro_eval_test',
                'postgresql+psycopg://test:secret@localhost/development',
                'postgresql+psycopg://test:secret@localhost/wayfaro_eval_test?options=-csearch_path=public']:
        with pytest.raises(ValueError):
            validate_live_database(url)


def test_all_prompt_versions_remain_evaluable():
    from app.services.matching.pipeline import run_match
    dataset = load_dataset()
    case = atomic(dataset)
    cv = document_text(dataset.documents[case.cv], FIXTURES)
    jd = document_text(dataset.documents[case.jd], FIXTURES)
    result = run_match(cv, jd, AtomicLLM())
    for version in ['1', '2', '3', '4', '5', '6', '7']:
        from test_match_engine import legacy_payload
        payload = {**result.model_dump(), 'prompt_version': version} if version in ('4', '5', '6', '7') else legacy_payload(result, version)
        parsed = TypeAdapter(AnalysisResult).validate_python(payload)
        assert evaluate(case, parsed, cv, jd)['classification_counts'] == {'TP': 1}


def test_atomic_json_preserves_each_original_status_and_document():
    import re
    dataset = load_dataset()
    source = (FIXTURES / 'atomic/atomic_cases.txt').read_text()
    for segment in re.split(r'\n(?=E\d{2}:)', '\n' + source):
        match = re.match(r'(E\d{2}): [^\n]+\nCV:(.*?)\nJD: (.*?)\nExpected: (MATCHED|UNVERIFIED)', segment, re.S)
        if not match:
            continue
        identifier, cv, jd, status = match.groups()
        case = atomic(dataset, identifier)
        assert case.expected[0].expected_status == status
        assert document_text(dataset.documents[case.cv], FIXTURES) == cv.strip()
        assert document_text(dataset.documents[case.jd], FIXTURES) == jd.strip()


def test_offline_cli_never_creates_engine_or_calls_http(monkeypatch):
    import evaluations.runner as runner

    def forbidden(*args, **kwargs):
        pytest.fail('Offline attempted external I/O')

    monkeypatch.setattr(runner, 'create_engine', forbidden)
    monkeypatch.setattr(httpx.Client, 'post', forbidden)
    assert main([]) == 0


def test_call_limit_stops_pipeline_before_next_reservation(monkeypatch):
    monkeypatch.setattr(settings, 'gemini_api_key', SecretStr('mock-key'))
    monkeypatch.setattr(settings, 'gemini_model', 'mock-model')
    dataset, counter, reservations = load_dataset(), CallCounter(1), []

    class Budget:
        def reserve(self, **kwargs):
            reservations.append(kwargs)
            return 1

        def finish(self, *args, **kwargs):
            pass

    def handler(request):
        document = json.loads(json.loads(request.content)['contents'][0]['parts'][0]['text'])
        payload = AtomicLLM().generate(MatchingSelection, '', document)
        return httpx.Response(200, json={'candidates': [{'finishReason': 'STOP', 'content': {
            'parts': [{'text': json.dumps(payload)}]}}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = GeminiMatchLLM(CountingClient(client, counter), budget=Budget())
        first = run_case(atomic(dataset), dataset, adapter, counter, max_attempts=1)
        assert first['failure'] is None
        record = run_case(atomic(dataset), dataset, adapter, counter, max_attempts=3)
    assert record['failure']['code'] == 'EVALUATION_CALL_LIMIT'
    assert record['operations']['http_calls'] == 0
    assert len(reservations) == 1
    assert record['operations']['retries'] == 0


def test_budget_denial_is_not_bypassed_or_counted_as_http(monkeypatch):
    from app.services.llm_budget import CallBudgetError
    monkeypatch.setattr(settings, 'gemini_api_key', SecretStr('mock-key'))
    monkeypatch.setattr(settings, 'gemini_model', 'mock-model')
    dataset, counter = load_dataset(), CallCounter(2)

    class Denied:
        def reserve(self, **kwargs):
            raise CallBudgetError('LLM_BUDGET_EXCEEDED')

    with httpx.Client(transport=httpx.MockTransport(lambda request: pytest.fail('Unexpected HTTP'))) as client:
        adapter = GeminiMatchLLM(CountingClient(client, counter), budget=Denied())
        record = run_case(atomic(dataset), dataset, adapter, counter)
    assert record['failure']['code'] == 'LLM_BUDGET_EXCEEDED'
    assert counter.calls == 0


def test_case_selection_categories_and_repeat_limit_validation():
    dataset = load_dataset()
    selected = select_cases(dataset, [], ['logical_conditions'], 2)
    assert {case.id for case in selected} == {'E16', 'E17'}
    with pytest.raises(SystemExit):
        main(['--repeats', '0'])
    with pytest.raises(SystemExit):
        main(['--max-attempts', '4'])


def test_ambiguous_alignment_is_excluded_without_becoming_false_negative():
    dataset = load_dataset()
    case = atomic(dataset)
    from app.services.matching.pipeline import run_match
    cv = document_text(dataset.documents[case.cv], FIXTURES)
    jd = document_text(dataset.documents[case.jd], FIXTURES)
    result = run_match(cv, jd, AtomicLLM())
    duplicate = result.requirements[0].model_copy(update={'id': 'duplicate'})
    result.requirements.append(duplicate)
    evaluation = evaluate(case, result, cv, jd)
    assert not evaluation['classification_counts']
    assert evaluation['alignment']['ambiguous']
    assert not evaluation['alignment']['missing']


def test_json_report_preserves_versions_expected_actual_and_numeric_usage(tmp_path):
    dataset = load_dataset()
    record = run_case(atomic(dataset), dataset, AtomicLLM(), CallCounter(2))
    report = make_report(dataset, [record], {'mode': 'mock', 'repeats': 1}, 'mock-model')
    path = tmp_path / 'nested/report.json'
    write_report(report, path)
    parsed = json.loads(path.read_text())
    assert parsed['dataset_version'] == '1.0.0'
    assert parsed['prompt_versions'] == ['7'] and parsed['schema_versions'] == ['2']
    assert parsed['cases'][0]['expected'][0]['status'] == 'MATCHED'
    assert parsed['cases'][0]['actual']['assessments'][0]['status'] == 'MATCHED'
    assert 'quote' not in parsed['cases'][0]['actual']['assessments'][0]
    assert parsed['metrics']['operations']['token_usage'] == [None]
    assert parsed['metrics']['evidence']['primary_selection']['value'] is None


def test_live_cli_mocked_end_to_end_limits_repeats_and_restores_logging(monkeypatch, capsys):
    monkeypatch.setattr(settings, 'llm_provider', 'gemini')
    import logging
    from contextlib import contextmanager
    import evaluations.runner as runner
    monkeypatch.setenv('RUN_GEMINI_EVALUATION', '1')
    monkeypatch.setenv('EVALUATION_DATABASE_URL', 'postgresql+psycopg://eval:secret@localhost/wayfaro_eval_mock')
    monkeypatch.setattr(settings, 'gemini_api_key', SecretStr('mock-key'))
    monkeypatch.setattr(settings, 'gemini_model', 'mock-model')
    captured, reservations, disposed = [], [], []
    previous_logging = logging.root.manager.disable

    class Engine:
        @contextmanager
        def connect(self):
            yield SimpleNamespace(scalar=lambda statement: 'wayfaro_eval_mock'
                if 'current_database' in str(statement) else 'call_limits')

        def dispose(self):
            disposed.append(True)

    class Budget:
        def __init__(self, sessions):
            pass

        def reserve(self, **kwargs):
            reservations.append(kwargs)
            return len(reservations)

        def finish(self, *args, **kwargs):
            pass

    def handler(request):
        document = json.loads(json.loads(request.content)['contents'][0]['parts'][0]['text'])
        payload = AtomicLLM().generate(MatchingSelection, '', document)
        return httpx.Response(200, json={'candidates': [{'finishReason': 'STOP', 'content': {
            'parts': [{'text': json.dumps(payload)}]}}]})

    client_class = httpx.Client
    monkeypatch.setattr(runner, 'create_engine', lambda *args, **kwargs: Engine())
    monkeypatch.setattr(runner, 'inspect', lambda engine: SimpleNamespace(get_table_names=lambda: ['llm_call_reservations']))
    monkeypatch.setattr(runner, 'sessionmaker', lambda engine: None)
    monkeypatch.setattr(runner, 'PostgresCallBudget', Budget)
    monkeypatch.setattr(runner.httpx, 'Client', lambda **kwargs: client_class(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(runner, 'write_report', lambda report, destination: captured.append(report))
    assert main(['--live', '--case-id', 'E01', '--repeats', '2', '--max-http-calls', '1']) == 1
    report = captured[0]
    assert len(report['cases']) == 2
    assert report['configuration']['estimated_max_http_calls'] == 1
    assert report['metrics']['operations']['http_calls'] == len(reservations) == 1
    assert report['cases'][1]['failure']['kind'] == 'call_limit'
    assert 'Maximum HTTP attempts: 1' in capsys.readouterr().out
    assert disposed and logging.root.manager.disable == previous_logging
    assert 'secret' not in json.dumps(report) and 'mock-key' not in json.dumps(report)


def test_live_flag_without_environment_is_insufficient_and_environment_without_flag_is_offline(monkeypatch):
    import evaluations.runner as runner
    monkeypatch.setenv('RUN_GEMINI_EVALUATION', '1')
    monkeypatch.setattr(runner, 'create_engine', lambda *args, **kwargs: pytest.fail('Unexpected DB access'))
    assert main([]) == 0


@pytest.mark.parametrize('failure', [None, 'http', 'timeout'])
def test_single_pipeline_runs_all_23_cases_once_with_budget_and_progress(monkeypatch, capsys, failure):
    monkeypatch.setattr(settings, 'llm_provider', 'gemini')
    from contextlib import contextmanager
    from app.services.matching.evidence_units import build_units
    import evaluations.runner as runner

    monkeypatch.setenv('RUN_GEMINI_EVALUATION', '1')
    monkeypatch.setenv('EVALUATION_DATABASE_URL', 'postgresql+psycopg://eval:test@localhost/wayfaro_eval_mock')
    monkeypatch.setattr(settings, 'gemini_api_key', SecretStr('mock-key'))
    monkeypatch.setattr(settings, 'gemini_model', 'mock-model')
    dataset = load_dataset()
    cases = {}
    for case in dataset.cases:
        cv_units = build_units(document_text(dataset.documents[case.cv], FIXTURES), 'cv')
        jd_units = build_units(document_text(dataset.documents[case.jd], FIXTURES), 'jd')
        cases[(tuple(u.quote for u in cv_units), tuple(u.quote for u in jd_units))] = (case, cv_units, jd_units)
    reports, reservations, requests = [], [], []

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
        assert len(requests) == len(reservations)
        body = json.loads(request.content)
        document = json.loads(body['contents'][0]['parts'][0]['text'])
        assert 'cv_units' in document and 'jd_units' in document and 'requirements' not in document
        case, cv_units, jd_units = cases[(tuple(u['text'] for u in document['cv_units']),
                                         tuple(u['text'] for u in document['jd_units']))]
        if case.id == 'E04' and failure == 'http':
            return httpx.Response(503, text='PRIVATE_PROVIDER_BODY')
        if case.id == 'E04' and failure == 'timeout':
            raise httpx.ReadTimeout('PRIVATE_PROVIDER_BODY', request=request)
        payload = {'extraction': {'requirements': [{
            'id': item.id, 'text': item.requirement, 'importance': item.importance or 'UNSPECIFIED',
            'jd_evidence_ids': [u.id for u in jd_units if any(q in u.quote for q in item.jd_quotes)],
        } for item in case.expected], 'responsibilities': [], 'excluded_eligibility_evidence_ids': []},
            'comparison': {'assessments': [{
                'requirement_id': item.id, 'status': item.expected_status,
                'cv_evidence_ids': [cv_units[0].id] if item.expected_status == 'MATCHED' else [],
            } for item in case.expected]}}
        return httpx.Response(200, json={'candidates': [{'finishReason': 'STOP', 'content': {
            'parts': [{'text': json.dumps(payload)}]}}], 'usageMetadata': {'totalTokenCount': 123}})

    original_client = httpx.Client
    monkeypatch.setattr(runner, 'create_engine', lambda *args, **kwargs: Engine())
    monkeypatch.setattr(runner, 'inspect', lambda engine: SimpleNamespace(get_table_names=lambda: ['llm_call_reservations']))
    monkeypatch.setattr(runner, 'sessionmaker', lambda engine: None)
    monkeypatch.setattr(runner, 'PostgresCallBudget', Budget)
    monkeypatch.setattr(runner.httpx, 'Client', lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(runner, 'write_report', lambda report, destination: reports.append((report, destination)))
    assert runner.main(['--live', '--max-cases', '23',
                        '--max-http-calls', '23']) == (0 if failure is None else 1)
    report, destination = reports[0]
    assert len(requests) == len(reservations) == report['metrics']['operations']['http_calls'] == 23
    assert len(report['cases']) == 23 and report['dataset_counts']['requirements'] == 56
    assert report['metrics']['operations']['retries'] == 0
    assert report['configuration']['estimated_max_http_calls'] == 23
    assert report['configuration']['prompt_version'] == '7'
    assert report['configuration']['pipeline'] == 'single'
    assert destination.name.endswith('.json')
    for record in report['cases']:
        assert record['operations']['attempts'] == record['operations']['http_calls'] == 1
        assert record['operations']['http_requests'][0]['phase'] == 'matching'
        assert record['operations']['http_requests'][0]['latency_seconds'] >= 0
    output = capsys.readouterr().out
    assert '[1/23] ai_fullstack_en started (single)' in output
    assert '[23/23] E20' in output and 'latency=' in output
    assert 'PRIVATE_PROVIDER_BODY' not in output + json.dumps(report)
    assert 'mock-key' not in output + json.dumps(report)


@pytest.mark.parametrize('arguments', [
    ['--repeats', '0'], ['--max-attempts', '4'],
    ['--max-http-calls', '0'], ['--max-cases', '0'],
])
def test_runner_rejects_invalid_execution_limits(arguments, monkeypatch):
    import evaluations.runner as runner
    monkeypatch.setattr(runner, 'create_engine', lambda *args, **kwargs: pytest.fail('Unexpected DB access'))
    with pytest.raises(SystemExit):
        runner.main(['--live', *arguments])


def test_single_mode_requires_opt_in_and_offline_never_generates(monkeypatch):
    import evaluations.runner as runner
    monkeypatch.delenv('RUN_GEMINI_EVALUATION', raising=False)
    monkeypatch.setattr(runner, 'create_engine', lambda *args, **kwargs: pytest.fail('Unexpected DB access'))
    monkeypatch.setattr(httpx.Client, 'post', lambda *args, **kwargs: pytest.fail('Unexpected HTTP'))
    assert runner.main(['--max-cases', '23', '--max-http-calls', '23']) == 0
    assert runner.main(['--live', '--max-cases', '23', '--max-http-calls', '23']) == 2
