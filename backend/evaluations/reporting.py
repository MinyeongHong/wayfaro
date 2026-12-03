"""Allowlisted normalized reports. Never serialize provider bodies or exceptions."""
from collections import Counter
import json
from pathlib import Path

from .evaluator import classification, metric


def actual_summary(result):
    # Keep normalized requirement text, statuses and ranges; omit rationale and source quotes.
    def ranges(items):
        return [{'start': item.start, 'end': item.end} for item in items]
    summary = {'prompt_version': result.prompt_version, 'schema_version': result.schema_version,
            'requirements': [{'index': index, 'importance': item.importance, 'text': item.text,
                              'jd_ranges': ranges(item.jd_evidence)}
                             for index, item in enumerate(result.requirements)],
            'assessments': [{'requirement_index': next((index for index, req in enumerate(result.requirements)
                                                      if req.id == item.requirement_id), None),
                             'status': item.status, 'cv_ranges': ranges(item.cv_evidence)}
                            for item in result.assessments]}

    if result.schema_version == '2':
        summary['responsibilities'] = [{'index': index, 'text': item.text,
                                       'jd_ranges': ranges(item.jd_evidence)}
                                      for index, item in enumerate(result.responsibilities)]
    return summary


def make_report(dataset, records, config, model):
    counts, extraction, evidence, failures = Counter(), Counter(), Counter(), Counter()
    duties = Counter()
    for record in records:
        if record['failure']:
            failures[record['failure']['kind']] += 1
        evaluation = record.get('evaluation')
        if evaluation:
            counts.update(evaluation['classification_counts'])
            extraction.update(evaluation['extraction'])
            evidence.update(evaluation['evidence_counts'])
            duties.update(evaluation.get('responsibility_counts', {}))
    completed = sum(record['failure'] is None for record in records)
    return {'report_version': '1', 'dataset_version': dataset.dataset_version,
            'model': model, 'prompt_versions': sorted({r['actual']['prompt_version'] for r in records if r['actual']}),
            'schema_versions': sorted({r['actual']['schema_version'] for r in records if r['actual']}),
            'configuration': config, 'cases': records,
            'metrics': {'classification': classification(counts),
                'extraction': {**dict(extraction),
                    'alignment_rate': metric(extraction['aligned'], extraction['expected']),
                    'missing_rate': metric(extraction['missing'], extraction['expected']),
                    'unaligned_addition_rate': metric(extraction['unaligned_additions'], extraction['actual']),
                    'importance_accuracy': metric(extraction['importance_correct'], extraction['importance_total']),
                    'importance_error_rate': metric(extraction['importance_total'] - extraction['importance_correct'], extraction['importance_total'])},
                'outcomes': {
                    'pipeline_failures': len(records) - completed,
                    'classification_disagreements': counts['FP'] + counts['FN'],
                    'unresolved_expected_requirements': extraction['expected'] - extraction['aligned'],
                    'ambiguous_expected_requirements': extraction['expected'] - extraction['aligned'] - extraction['missing']},
                'responsibilities': {**dict(duties),
                    'coverage': metric(duties['aligned'], duties['expected']),
                    'exact_ranges': metric(duties['range_valid'], duties['range_total']),
                    'expected_empty': metric(duties['empty_correct'], duties['empty_total'])},
                'conditions': {'automatic_score': None, 'policy': 'Manual review only; no lexical equivalence score.'},
                'evidence': {'exact_ranges': metric(evidence['range_valid'], evidence['range_total']),
                    'primary_selection': metric(evidence['primary_selected'], evidence['primary_total']),
                    'related_selection': metric(evidence['related_selected'], evidence['related_total']),
                    'related_missing': metric(evidence['related_total'] - evidence['related_selected'], evidence['related_total']),
                    'primary_missing': metric(evidence['primary_total'] - evidence['primary_selected'], evidence['primary_total']),
                    'weak_only_selection': metric(evidence['weak_only'], evidence['weak_evaluable']),
                    'expected_empty': metric(evidence['empty_correct'], evidence['empty_total'])},
                'operations': {'completion': metric(completed, len(records)), 'failure_types': dict(failures),
                    'http_calls': sum(r['operations']['http_calls'] for r in records),
                    'pipeline_attempts': sum(r['operations']['attempts'] for r in records),
                    'retries': sum(r['operations']['retries'] for r in records),
                    'latency_seconds': sum(r['operations']['latency_seconds'] for r in records),
                    'token_usage': [r['operations']['token_usage'] for r in records]},
                'denominators': {
                    'classification': 'Only completed, uniquely fully source-aligned requirements with valid evidence; MATCHED positive.',
                    'extraction': 'Declared requirements and extracted requirements in completed pipeline runs only.',
                    'evidence': 'Exact ranges: all evaluated spans. Gold selection: annotated spans in uniquely aligned requirements only.',
                    'responsibilities': 'Coverage uses explicitly annotated duties only; exact ranges use all returned duty spans. Never included in requirement classification.',
                    'operations': 'All selected case repetitions, including failed runs.',
                    'zero': 'null means N/A. Unaligned additions are not confirmed hallucinations.',
                    'conditions': 'AND/OR, level, duration and employment provenance require manual semantic review.'}}}


def write_report(report, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def console_summary(report):
    metrics = report['metrics']
    def show(item):
        value = item['value']
        return 'N/A' if value is None else f'{value:.3f} ({item["numerator"]}/{item["denominator"]})'
    return '\n'.join([
        f'Dataset: {report["dataset_version"]}; runs: {len(report["cases"])}',
        'Completion: ' + show(metrics['operations']['completion']),
        *[key + ': ' + show(metrics['classification'][key]) for key in ('accuracy', 'precision', 'recall', 'f1')],
        f'HTTP calls: {metrics["operations"]["http_calls"]}; retries: {metrics["operations"]["retries"]}',
        'Semantic condition/provenance judgments require manual review.'])
