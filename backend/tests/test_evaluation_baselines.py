"""Public artifact provenance, content boundaries and metric integrity; no external I/O."""
from collections import Counter
import json
from pathlib import Path
import re

import pytest

from evaluations.schemas import FIXTURES, document_text, load_dataset
from app.services.matching.evidence_units import build_units

BASELINES = Path(__file__).parents[1] / 'evaluations' / 'baselines'


def leaves(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from leaves(item)
    elif isinstance(value, list):
        for item in value:
            yield from leaves(item)
    else:
        yield value


@pytest.mark.parametrize('name', ['prompt_v3_run_1.json', 'prompt_v3_run_2.json'])
def test_public_baseline_is_synthetic_bounded_and_contains_no_full_cv(name):
    dataset = load_dataset()
    known = {case.id: case for case in dataset.cases}
    report = json.loads((BASELINES / name).read_text())
    assert report['dataset_version'] == dataset.dataset_version
    assert report['model'] == 'gemini-3.1-flash-lite'
    assert report['prompt_versions'] == ['3'] and report['schema_versions'] == ['1']
    assert {case['case_id'] for case in report['cases']} == set(known)
    assert set(report['configuration']) == {
        'mode', 'case_ids', 'categories', 'repeats', 'max_cases', 'max_http_calls',
        'max_attempts', 'pipeline', 'prompt_version', 'estimated_max_http_calls'}
    text_values = [value for value in leaves(report) if isinstance(value, str)]
    combined = '\n'.join(text_values)
    for pattern in [r'AIza[\w-]{20,}', r'sk-[\w-]{15,}', r'postgres(?:ql)?(?:\+\w+)?://',
                    r'https?://', r'(?i)bearer\s+\S+', r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}',
                    r'/Users/|/home/|localhost|127\.0\.0\.1']:
        assert not re.search(pattern, combined), 'Public artifact contains a prohibited content pattern'
    for record in report['cases']:
        case = known[record['case_id']]
        cv = document_text(dataset.documents[case.cv], FIXTURES)
        jd = document_text(dataset.documents[case.jd], FIXTURES)
        assert not any(cv.strip() in value for value in text_values)
        assert record['cv_ref'] == case.cv and record['jd_ref'] == case.jd
        assert record['expectation_scope'] == case.scope
        for actual, expected in zip(record['expected'], case.expected, strict=True):
            notes = expected.notes[1:] if case.id == 'E20' else expected.notes
            assert actual == {'id': expected.id, 'requirement': expected.requirement,
                'status': expected.expected_status, 'importance': expected.importance,
                'jd_anchors': expected.jd_quotes, 'notes': notes}
        if record['actual'] is None:
            continue
        actual = record['actual']
        assert set(actual) == {'prompt_version', 'schema_version', 'requirements', 'assessments'}
        jd_ranges = {(unit.start, unit.end) for unit in build_units(jd, 'jd')}
        cv_ranges = {(unit.start, unit.end) for unit in build_units(cv, 'cv')}
        for item in actual['requirements']:
            assert set(item) == {'index', 'importance', 'text', 'jd_ranges'}
            assert item['text'] in jd or any(
                item['text'].rstrip('.') == e.requirement.rstrip('.') for e in case.expected)
            assert all(set(span) == {'start', 'end'} and (span['start'], span['end']) in jd_ranges
                       for span in item['jd_ranges'])
        for item in actual['assessments']:
            assert set(item) == {'requirement_index', 'status', 'cv_ranges'}
            assert all(set(span) == {'start', 'end'} and (span['start'], span['end']) in cv_ranges
                       for span in item['cv_ranges'])


@pytest.mark.parametrize('name', ['prompt_v3_run_1.json', 'prompt_v3_run_2.json'])
def test_public_baseline_metric_counts_are_consistent_with_case_results(name):
    report = json.loads((BASELINES / name).read_text())
    counts = Counter()
    completed = calls = valid = total = aligned = expected_total = 0
    for case in report['cases']:
        completed += case['failure'] is None
        calls += case['operations']['http_calls']
        assert case['operations']['retries'] == 0
        if case['evaluation'] is None:
            continue
        evaluation = case['evaluation']
        for item in evaluation['comparisons']:
            expected = item['expected_status'] == 'MATCHED'
            actual = item['actual_status'] == 'MATCHED'
            counts[('TP' if actual else 'FN') if expected else ('FP' if actual else 'TN')] += 1
        valid += evaluation['evidence_counts']['range_valid']
        total += evaluation['evidence_counts']['range_total']
        aligned += evaluation['extraction']['aligned']
        expected_total += evaluation['extraction']['expected']
    metrics = report['metrics']
    for key in ('TP', 'TN', 'FP', 'FN'):
        assert metrics['classification'][key] == counts[key]
    for key, numerator, denominator in [
        ('accuracy', counts['TP'] + counts['TN'], sum(counts.values())),
        ('precision', counts['TP'], counts['TP'] + counts['FP']),
        ('recall', counts['TP'], counts['TP'] + counts['FN']),
    ]:
        value = metrics['classification'][key]
        assert value['numerator'] == numerator and value['denominator'] == denominator
        assert value['value'] == (numerator / denominator if denominator else None)
    assert metrics['evidence']['exact_ranges'] == {
        'numerator': valid, 'denominator': total, 'value': valid / total}
    assert metrics['extraction']['alignment_rate'] == {
        'numerator': aligned, 'denominator': expected_total, 'value': aligned / expected_total}
    assert metrics['operations']['completion']['numerator'] == completed
    assert metrics['operations']['completion']['denominator'] == len(report['cases'])
    assert metrics['operations']['http_calls'] == calls == 23


@pytest.mark.parametrize('name,count', [('prompt_v4_focused.json', 10), ('prompt_v4_full.json', 33)])
def test_v4_baseline_privacy_provenance_and_metric_integrity(name, count):
    from evaluations.reporting import make_report
    from evaluations.schemas import Dataset

    base, focused = load_dataset(), load_dataset(FIXTURES / 'prompt_v4')
    dataset = focused if count == 10 else Dataset(
        dataset_version=base.dataset_version + '+' + focused.dataset_version,
        synthetic_only=True, documents={**base.documents, **focused.documents},
        cases=base.cases + focused.cases)
    report = json.loads((BASELINES / name).read_text())
    assert report['dataset_version'] == dataset.dataset_version
    assert report['prompt_versions'] == ['4'] and report['schema_versions'] == ['2']
    known = {case.id: case for case in dataset.cases}
    assert len(report['cases']) == count
    assert {record['case_id'] for record in report['cases']} == set(known)
    values = [value for value in leaves(report) if isinstance(value, str)]
    combined = '\n'.join(values)
    for pattern in [r'AIza[\w-]{20,}', r'sk-[\w-]{15,}', r'postgres(?:ql)?(?:\+\w+)?://',
                    r'https?://', r'(?i)bearer\s+\S+', r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}',
                    r'/Users/|/home/|localhost|127\.0\.0\.1']:
        assert not re.search(pattern, combined)
    for record in report['cases']:
        case = known[record['case_id']]
        cv = document_text(dataset.documents[case.cv], FIXTURES)
        jd = document_text(dataset.documents[case.jd], FIXTURES)
        assert not any(cv.strip() in value for value in values)
        assert record['cv_ref'] == case.cv and record['jd_ref'] == case.jd
        for actual, expected in zip(record['expected'], case.expected, strict=True):
            assert actual == {'id': expected.id, 'requirement': expected.requirement,
                'status': expected.expected_status, 'importance': expected.importance,
                'jd_anchors': expected.jd_quotes,
                'notes': expected.notes[1:] if case.id == 'E20' else expected.notes}
        if record['actual'] is None:
            continue
        actual = record['actual']
        assert set(actual) == {'prompt_version', 'schema_version', 'requirements',
                               'assessments', 'responsibilities'}
        for field in ('requirements', 'responsibilities'):
            for item in actual[field]:
                assert set(item) == ({'index', 'importance', 'text', 'jd_ranges'}
                                     if field == 'requirements' else {'index', 'text', 'jd_ranges'})
                for span in item['jd_ranges']:
                    assert set(span) == {'start', 'end'}
                    assert (span['start'], span['end']) in {
                        (unit.start, unit.end) for unit in build_units(jd, 'jd')}
        for item in actual['assessments']:
            assert set(item) == {'requirement_index', 'status', 'cv_ranges'}
            for span in item['cv_ranges']:
                assert set(span) == {'start', 'end'}
                assert (span['start'], span['end']) in {
                    (unit.start, unit.end) for unit in build_units(cv, 'cv')}
    recalculated = make_report(dataset, report['cases'], report['configuration'], report['model'])
    assert recalculated['metrics'] == report['metrics']
    assert report['metrics']['operations']['http_calls'] == count
    assert report['metrics']['operations']['retries'] == 0
    assert report['metrics']['responsibilities']['coverage'] == {
        'numerator': 12, 'denominator': 12, 'value': 1.0}
