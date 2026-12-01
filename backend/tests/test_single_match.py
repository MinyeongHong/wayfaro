"""Shared production/evaluation single-call contracts; mocked provider only."""
import json
import httpx
import pytest
from pydantic import SecretStr
from app.config import settings
from app.services.matching.evidence_units import build_units
from app.services.matching.llm import GeminiMatchLLM, MatchError
from app.services.matching.pipeline import run_match, MATCHING_PROMPT
from app.services.matching.schemas import MatchingSelection
from evaluations.evaluator import evaluate
from evaluations.runner import CallCounter, CountingClient, run_case
from evaluations.schemas import FIXTURES, document_text, load_dataset

@pytest.fixture
def sources():
    dataset = load_dataset()
    case = next(item for item in dataset.cases if item.id == 'ai_fullstack_en')
    cv = document_text(dataset.documents[case.cv], FIXTURES)
    jd = document_text(dataset.documents[case.jd], FIXTURES)
    units = build_units(jd, 'jd')
    extraction = {'requirements': [{
        'id': 'generated-' + item.id, 'text': item.requirement, 'importance': item.importance,
        'jd_evidence_ids': [unit.id for unit in units if item.jd_quotes[0] in unit.quote],
    } for item in case.expected], 'excluded_eligibility_evidence_ids': []}
    comparison = {'assessments': [{
        'requirement_id': 'generated-' + item.id, 'status': item.expected_status,
        'rationale': 'Deterministic mock only, not model quality evidence',
        'cv_evidence_ids': ['cv_0001'] if item.expected_status == 'MATCHED' else [],
    } for item in case.expected]}
    return dataset, case, cv, jd, extraction, comparison


class SelectionMock:
    model = 'mock-model'

    def __init__(self, extraction, comparison):
        self.extraction, self.comparison = extraction, comparison
        self.calls = []

    def generate(self, schema, instruction, document):
        self.calls.append((schema, document))
        assert schema is MatchingSelection
        return {'extraction': self.extraction, 'comparison': self.comparison}


def test_shared_engine_has_one_call_and_exact_source_units(sources):
    _, case, cv, jd, extraction, comparison = sources
    llm = SelectionMock(extraction, comparison)
    result = run_match(cv, jd, llm)
    assert len(llm.calls) == 1
    assert llm.calls[0][1] == {'cv_units': [u.for_llm() for u in build_units(cv, 'cv')],
                             'jd_units': [u.for_llm() for u in build_units(jd, 'jd')]}
    assert len(result.requirements) == len(case.expected) == 11
    assert result.prompt_version == '3' and result.schema_version == '1'
    assert result.score is None and result.work_eligibility == 'NOT_ASSESSED'
    assert sum(evaluate(case, result, cv, jd)['classification_counts'].values()) == 11


@pytest.mark.parametrize('change,code', [
    ('unknown', 'EVIDENCE_UNKNOWN_ID'), ('source', 'EVIDENCE_WRONG_SOURCE'),
    ('duplicate', 'EVIDENCE_DUPLICATE_ID'), ('coverage', 'ASSESSMENT_COVERAGE'),
    ('without_evidence', 'MATCH_WITHOUT_EVIDENCE'), ('too_many', 'EVIDENCE_COUNT_INVALID'),
])
def test_single_call_retains_all_id_and_policy_rejections(sources, change, code):
    _, _, cv, jd, extraction, comparison = sources
    item = next(item for item in comparison['assessments'] if item['status'] == 'MATCHED')
    if change == 'unknown':
        item['cv_evidence_ids'] = ['cv_unknown']
    elif change == 'source':
        item['cv_evidence_ids'] = ['jd_0001']
    elif change == 'duplicate':
        item['cv_evidence_ids'] = ['cv_0001', 'cv_0001']
    elif change == 'coverage':
        comparison['assessments'].pop()
    elif change == 'without_evidence':
        item['cv_evidence_ids'] = []
    else:
        item['cv_evidence_ids'] = ['cv_0001'] * 9
    llm = SelectionMock(extraction, comparison)
    with pytest.raises(MatchError, match=code):
        run_match(cv, jd, llm)
    assert len(llm.calls) == 1


def test_single_call_rejects_orphan_assessments_when_no_requirements(sources):
    _, _, cv, jd, _, comparison = sources
    with pytest.raises(MatchError, match='ASSESSMENT_COVERAGE'):
        run_match(cv, jd, SelectionMock(
            {'requirements': [], 'excluded_eligibility_evidence_ids': []}, comparison))



def test_each_analysis_reserves_one_http_and_records_usage(sources, monkeypatch):
    dataset, case, _, _, extraction, comparison = sources
    monkeypatch.setattr(settings, 'gemini_api_key', SecretStr('mock-key'))
    monkeypatch.setattr(settings, 'gemini_model', 'mock-model')
    counter, reservations, requests = CallCounter(3), [], []

    class Budget:
        def reserve(self, **kwargs):
            reservations.append(kwargs)
            return len(reservations)

        def finish(self, *args, **kwargs):
            pass

    def handler(request):
        requests.append(request)
        assert len(requests) == len(reservations)
        return httpx.Response(200, json={'candidates': [{'finishReason': 'STOP', 'content': {
            'parts': [{'text': json.dumps({'extraction': extraction, 'comparison': comparison})}]}}],
            'usageMetadata': {'totalTokenCount': 123}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = GeminiMatchLLM(CountingClient(client, counter), budget=Budget())
        for _ in range(3):
            record = run_case(case, dataset, adapter, counter)
            assert record['failure'] is None and record['operations']['http_calls'] == 1
        blocked = run_case(case, dataset, adapter, counter)
    assert blocked['failure']['code'] == 'EVALUATION_CALL_LIMIT'
    assert len(requests) == counter.calls == len(reservations) == 3
    assert all(r['latency_seconds'] >= 0 and r['token_usage'] == {'totalTokenCount': 123} for r in counter.requests)


@pytest.mark.parametrize('failure', ['http', 'timeout'])
def test_provider_failure_is_timed_without_retry(sources, monkeypatch, failure):
    dataset, case, _, _, _, _ = sources
    monkeypatch.setattr(settings, 'gemini_api_key', SecretStr('mock-key'))
    monkeypatch.setattr(settings, 'gemini_model', 'mock-model')
    counter = CallCounter(3)

    class Budget:
        def reserve(self, **kwargs):
            return 1

        def finish(self, *args, **kwargs):
            pass

    def handler(request):
        if failure == 'timeout':
            raise httpx.ReadTimeout('PRIVATE_PROVIDER_BODY', request=request)
        return httpx.Response(503, text='PRIVATE_PROVIDER_BODY')

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        record = run_case(case, dataset, GeminiMatchLLM(CountingClient(client, counter), budget=Budget()), counter)
    assert counter.calls == 1 and record['operations']['retries'] == 0
    assert record['operations']['http_requests'][0]['latency_seconds'] >= 0
    assert record['failure']['stage'] is None
    assert 'PRIVATE' not in json.dumps(record) and 'mock-key' not in json.dumps(record)


def test_prompt_separates_jd_inventory_classification_and_related_experience():
    assert 'independently of CV relevance' in MATCHING_PROMPT
    assert 'Never omit an unrelated or unsatisfied requirement' in MATCHING_PROMPT
    assert 'recheck JD units for missing requirements' in MATCHING_PROMPT
    assert 'Related experience alone does not establish a match' in MATCHING_PROMPT
    assert 'Do not force unrelated evidence' in MATCHING_PROMPT
    assert 'PostgreSQL schema experience' in MATCHING_PROMPT
    schema = json.dumps(MatchingSelection.model_json_schema())
    assert '"quote"' not in schema and '"start"' not in schema and '"end"' not in schema


def test_related_evidence_does_not_promote_unverified(sources):
    _, _, cv, jd, extraction, comparison = sources
    for item in comparison['assessments']:
        if item['status'] == 'UNVERIFIED':
            item['cv_evidence_ids'] = ['cv_0001']
    result = run_match(cv, jd, SelectionMock(extraction, comparison))
    unverified = [item for item in result.assessments if item.status == 'UNVERIFIED']
    assert unverified and all(item.cv_evidence for item in unverified)
    assert all(s.kind == 'ASK_CONFIRMATION' for s in result.cv_suggestions
               if s.requirement_id in {item.requirement_id for item in unverified})


def test_empty_extraction_and_comparison_are_accepted_with_one_call(sources):
    _, _, cv, jd, _, _ = sources
    llm = SelectionMock({'requirements': [], 'excluded_eligibility_evidence_ids': []}, {'assessments': []})
    result = run_match(cv, jd, llm)
    assert not result.requirements and not result.assessments and len(llm.calls) == 1


def test_korean_jd_requirements_survive_even_with_unrelated_cv():
    dataset = load_dataset()
    case = next(c for c in dataset.cases if c.id == 'ai_fullstack_ko')
    jd = document_text(dataset.documents[case.jd], FIXTURES)
    cv = 'Only unrelated retail inventory experience is described here.'
    units = build_units(jd, 'jd')
    extraction = {'requirements': [{'id': e.id, 'text': e.requirement, 'importance': e.importance,
        'jd_evidence_ids': [u.id for u in units if e.jd_quotes[0] in u.quote]} for e in case.expected],
        'excluded_eligibility_evidence_ids': []}
    comparison = {'assessments': [{'requirement_id': e.id, 'status': 'UNVERIFIED',
        'rationale': 'No relevant evidence', 'cv_evidence_ids': []} for e in case.expected]}
    result = run_match(cv, jd, SelectionMock(extraction, comparison))
    assert len(result.requirements) == 11
    assert {'A08', 'A09'} <= {r.id for r in result.requirements}
    assert all(a.status == 'UNVERIFIED' and not a.cv_evidence for a in result.assessments)


@pytest.mark.parametrize('identifier,related', [('E20', True), ('E19', False)])
def test_related_experience_and_no_relevant_experience_keep_unverified(identifier, related):
    dataset = load_dataset()
    case = next(c for c in dataset.cases if c.id == identifier)
    cv = document_text(dataset.documents[case.cv], FIXTURES)
    jd = document_text(dataset.documents[case.jd], FIXTURES)
    extraction = {'requirements': [{'id': identifier, 'text': case.expected[0].requirement,
        'importance': 'UNSPECIFIED', 'jd_evidence_ids': ['jd_0001']}],
        'excluded_eligibility_evidence_ids': []}
    comparison = {'assessments': [{'requirement_id': identifier, 'status': 'UNVERIFIED',
        'rationale': 'Related is not sufficient', 'cv_evidence_ids': ['cv_0001'] if related else []}]}
    result = run_match(cv, jd, SelectionMock(extraction, comparison))
    assert result.unverified_count == 1 and result.matched_count == 0
    assert bool(result.assessments[0].cv_evidence) == related
    assert result.cv_suggestions[0].kind == 'ASK_CONFIRMATION'


def test_production_worker_and_evaluator_reference_same_engine():
    from app.services.matching import worker
    from evaluations import runner
    assert worker.run_match is run_match
    assert runner.run_match is run_match
