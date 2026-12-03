"""Deterministic source alignment and metrics; no semantic judge or provider calls."""
from collections import Counter

from .schemas import unique_span


def metric(numerator, denominator):
    return {'numerator': numerator, 'denominator': denominator,
            'value': numerator / denominator if denominator else None}


def classification(counts):
    tp, tn, fp, fn = (counts.get(key, 0) for key in ('TP', 'TN', 'FP', 'FN'))
    return {**{key: counts.get(key, 0) for key in ('TP', 'TN', 'FP', 'FN')},
            'accuracy': metric(tp + tn, tp + tn + fp + fn),
            'precision': metric(tp, tp + fp), 'recall': metric(tp, tp + fn),
            'f1': metric(2 * tp, 2 * tp + fp + fn)}


def covers(spans, target):
    start, end = target
    cursor = start
    for a, b in sorted(spans):
        if a > cursor:
            break
        cursor = max(cursor, b)
        if cursor >= end:
            return True
    return False


def align_requirements(expected, requirements, jd):
    anchors = [[unique_span(jd, quote) for quote in item.jd_quotes] for item in expected]
    candidates = []
    for requirement in requirements:
        spans = [(span.start, span.end) for span in requirement.jd_evidence]
        candidates.append([index for index, targets in enumerate(anchors)
            if any(a < d and c < b for a, b in spans for c, d in targets)])
    frequency = Counter(index for indexes in candidates for index in indexes)
    aligned = {}
    ambiguous = []
    added = []
    for actual_index, indexes in enumerate(candidates):
        if not indexes:
            added.append(actual_index)
            continue
        spans = [(span.start, span.end) for span in requirements[actual_index].jd_evidence]
        if len(indexes) == 1 and frequency[indexes[0]] == 1 and all(
                covers(spans, target) for target in anchors[indexes[0]]):
            aligned[indexes[0]] = actual_index
        else:
            ambiguous.append({'actual_index': actual_index,
                              'expected_ids': [expected[index].id for index in indexes]})
    return {'aligned': aligned, 'ambiguous': ambiguous, 'unaligned_actual': added,
            'missing': [item.id for index, item in enumerate(expected) if not frequency[index]]}


def evaluate(case, result, cv, jd):
    all_spans = [(span, jd) for item in result.requirements for span in item.jd_evidence]
    all_spans += [(span, jd) for span in result.excluded_eligibility_evidence]
    all_spans += [(span, cv) for item in result.assessments for span in item.cv_evidence]
    all_spans += [(span, cv) for item in getattr(result, "cv_suggestions", []) for span in item.cv_evidence]
    valid = sum(0 <= span.start < span.end <= len(source)
                and source[span.start:span.end] == span.quote for span, source in all_spans)
    alignment = align_requirements(case.expected, result.requirements, jd)
    counts = Counter()
    importance_correct = importance_total = 0
    evidence = Counter(range_valid=valid, range_total=len(all_spans))
    manual = []
    comparisons = []
    assessments = {item.requirement_id: item for item in result.assessments}
    for expected_index, actual_index in alignment['aligned'].items():
        expected = case.expected[expected_index]
        requirement = result.requirements[actual_index]
        actual = assessments.get(requirement.id)
        if actual is None or valid != len(all_spans):
            manual.append({'expected_id': expected.id, 'reason': 'INVALID_RESULT_OR_EVIDENCE'})
            continue
        positive = actual.status == 'MATCHED'
        label = ('TP' if positive else 'FN') if expected.expected_status == 'MATCHED' else ('FP' if positive else 'TN')
        counts[label] += 1
        comparisons.append({'expected_id': expected.id, 'actual_index': actual_index,
                            'expected_status': expected.expected_status, 'actual_status': actual.status,
                            'classification': label})
        if expected.importance is not None:
            importance_total += 1
            importance_correct += expected.importance == requirement.importance
        spans = [(span.start, span.end) for span in actual.cv_evidence]
        for field, prefix in [('primary_quotes', 'primary'), ('related_quotes', 'related')]:
            quotes = getattr(expected, field)
            evidence[prefix + '_total'] += len(quotes)
            evidence[prefix + '_selected'] += sum(covers(spans, unique_span(cv, quote)) for quote in quotes)
        if expected.weak_quotes:
            evidence['weak_evaluable'] += 1
            weak_selected = any(covers(spans, unique_span(cv, quote)) for quote in expected.weak_quotes)
            primary_selected = bool(expected.primary_quotes) and all(
                covers(spans, unique_span(cv, quote)) for quote in expected.primary_quotes)
            evidence['weak_only'] += weak_selected and not primary_selected
        if expected.expect_empty:
            evidence['empty_total'] += 1
            evidence['empty_correct'] += not actual.cv_evidence
        manual.append({'expected_id': expected.id, 'actual_index': actual_index,
                       'reason': 'SEMANTIC_AND_OR_LEVEL_DURATION_AND_PROVENANCE_REVIEW'})
        if not (expected.primary_quotes or expected.related_quotes or expected.expect_empty):
            manual.append({'expected_id': expected.id, 'reason': 'NO_EVIDENCE_GOLD_ANNOTATION'})
    for item in alignment['ambiguous']:
        manual.append({**item, 'reason': 'AMBIGUOUS_OR_PARTIAL_ALIGNMENT'})
    for actual_index in alignment['unaligned_actual']:
        manual.append({'actual_index': actual_index, 'reason': 'UNALIGNED_ADDITION_OR_OUT_OF_SCOPE'})
    duties = getattr(result, 'responsibilities', [])
    duty_spans = [span for item in duties for span in item.jd_evidence]
    duty_valid = sum(0 <= span.start < span.end <= len(jd) and jd[span.start:span.end] == span.quote
                     for span in duty_spans)
    responsibility_metrics = {'range_valid': duty_valid, 'range_total': len(duty_spans),
                              'actual': len(duties), 'expected': 0, 'aligned': 0,
                              'annotated_cases': 0, 'empty_correct': 0, 'empty_total': 0,
                              'missing': 0, 'ambiguous_expected': 0, 'unaligned_actual': 0}
    if case.responsibilities is not None:
        responsibility_metrics['annotated_cases'] = 1
        responsibility_metrics['expected'] = len(case.responsibilities)
        duty_alignment = align_requirements(case.responsibilities, duties, jd)
        responsibility_metrics['aligned'] = len(duty_alignment['aligned'])
        responsibility_metrics['missing'] = len(duty_alignment['missing'])
        responsibility_metrics['ambiguous_expected'] = len(case.responsibilities) - len(duty_alignment['aligned']) - len(duty_alignment['missing'])
        responsibility_metrics['unaligned_actual'] = len(duty_alignment['unaligned_actual'])
        if not case.responsibilities:
            responsibility_metrics['empty_total'] = 1
            responsibility_metrics['empty_correct'] = not duties
        for item in duty_alignment['ambiguous']:
            manual.append({**item, 'reason': 'RESPONSIBILITY_ALIGNMENT_REVIEW'})
        for actual_index in duty_alignment['unaligned_actual']:
            manual.append({'actual_index': actual_index, 'reason': 'UNALIGNED_RESPONSIBILITY_REVIEW'})
    return {'responsibility_counts': responsibility_metrics, 'classification_counts': dict(counts), 'comparisons': comparisons,
            'alignment': {**alignment, 'aligned': [
                {'expected_id': case.expected[index].id, 'actual_index': actual}
                for index, actual in alignment['aligned'].items()]},
            'extraction': {'expected': len(case.expected), 'actual': len(result.requirements),
                'aligned': len(alignment['aligned']), 'missing': len(alignment['missing']),
                'unaligned_additions': len(alignment['unaligned_actual']),
                'importance_correct': importance_correct, 'importance_total': importance_total},
            'evidence_counts': dict(evidence), 'manual_review': manual}
