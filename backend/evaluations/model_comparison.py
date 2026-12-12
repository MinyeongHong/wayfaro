"""Production-prompt model comparison: 12 synthetic cases + 3 explicitly opted-in private pairs."""
import argparse
import copy
from datetime import datetime, timezone
import json
import logging
import os
import time
from types import SimpleNamespace

import httpx
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.services.llm_budget import PostgresCallBudget
from app.services.matching.llm import GeminiMatchLLM
from app.services.matching.pipeline import PROMPT_VERSION
from .reporting import make_report
from .runner import CallCounter, CountingClient, run_case, validate_live_database
from .schemas import Case, Document, FIXTURES, load_dataset

MODELS = ('gemini-3.1-flash-lite', 'gemini-3.5-flash-lite', 'gemini-4-hydrogen','gemini-3.8-flash')
CASE_IDS = ('V401', 'V402', 'V405', 'V408', 'V409', 'ai_fullstack_en',
            'ai_fullstack_ko', 'ai_infrastructure_en', 'E03', 'E05', 'E10', 'E20')
PRIVATE_PAIRS = (('nic_cv.txt', 'salesforce_jd.txt'), ('mia_cv.txt', 'ai_engineer_jd.txt'),
                 ('mia_cv.txt', 'ai_engineer_ko_jd.txt'))
PRIVATE_ROOT = FIXTURES.parent / 'private'
MIN_HTTP_INTERVAL_SECONDS = 13.0


class SpacedClient:
    """Start-to-start pacing outside CountingClient's HTTP response timer."""
    def __init__(self, client, *, clock=None, sleep=None):
        self.client = client
        self.clock = clock or time.monotonic
        self.sleep = sleep or time.sleep
        self.previous_start = None
        self.wait_seconds = 0.0
        self.intervals = []

    def post(self, *args, **kwargs):
        if self.previous_start is not None:
            remaining = MIN_HTTP_INTERVAL_SECONDS - (self.clock() - self.previous_start)
            if remaining > 0:
                before = self.clock()
                while remaining > 0:
                    self.sleep(remaining)
                    remaining = MIN_HTTP_INTERVAL_SECONDS - (self.clock() - self.previous_start)
                self.wait_seconds += self.clock() - before
        started = self.clock()
        self.intervals.append(None if self.previous_start is None else started - self.previous_start)
        self.previous_start = started
        return self.client.post(*args, **kwargs)


def synthetic_dataset():
    base, focused = load_dataset(), load_dataset(FIXTURES / 'prompt_v4')
    known = {case.id: case for case in base.cases + focused.cases}
    return base.model_copy(update={
        'dataset_version': base.dataset_version + '+' + focused.dataset_version + '+model-subset-1',
        'documents': {**base.documents, **focused.documents},
        'cases': [known[identifier] for identifier in CASE_IDS]})


def private_files(root):
    if root.is_symlink():
        raise ValueError('Unsafe private directory')
    paths = {name: root / name for pair in PRIVATE_PAIRS for name in pair}
    for path in paths.values():
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError('Unsafe private input')
    return paths


def private_dataset(root):
    documents, cases = {}, []
    for name, path in private_files(root).items():
        # Preserve CRLF/Unicode exactly, unlike universal-newline text reads.
        original = path.read_bytes().decode('utf-8')
        if len(original.strip()) < 30 or len(original) > 40000 or '\x00' in original:
            raise ValueError('Invalid private input')
        documents[name] = Document(text=original)
    for index, (cv, jd) in enumerate(PRIVATE_PAIRS, 1):
        cases.append(Case(id=f'P{index:02}', category='private_unannotated', cv=cv, jd=jd,
            expected=[], responsibilities=None,
            scope='Private input; no gold labels. Classification/alignment/relevance require manual review.'))
    # Do not label real documents synthetic or alter the synthetic fixture contract.
    return SimpleNamespace(dataset_version='private-unannotated-1', documents=documents, cases=cases)


def comparison_report(synthetic, private, records, model):
    config = {'architecture': 'A', 'prompt_version': PROMPT_VERSION, 'pipeline': 'single',
              'max_attempts': 1, 'repeats': 1, 'max_http_calls': 15,
              'minimum_http_interval_seconds': MIN_HTTP_INTERVAL_SECONDS,
              'latency_policy': 'Start-to-start pacing; latency_seconds excludes pacing wait.',
              'selected_synthetic_case_ids': list(CASE_IDS), 'private_upload_consent': True}
    records = copy.deepcopy(records)
    all_metrics = make_report(synthetic, records, config, model)['metrics']['operations']
    all_metrics['pacing_wait_seconds'] = sum(r['operations'].get('pacing_wait_seconds', 0) for r in records)
    all_metrics['wall_latency_seconds'] = sum(r['operations'].get('wall_latency_seconds',
                                            r['operations']['latency_seconds']) for r in records)
    synthetic_records = records[:len(synthetic.cases)]
    private_records = records[len(synthetic.cases):]
    public_part = make_report(synthetic, synthetic_records, config, model)
    private_part = make_report(private, private_records, config, model)
    # No private gold labels: never report unannotated items as extraction errors or accuracy.
    private_metrics = {key: private_part['metrics'][key] for key in ('operations', 'evidence')}
    private_metrics['responsibilities'] = {'exact_ranges': private_part['metrics']['responsibilities']['exact_ranges']}
    private_metrics.update(classification=None, extraction_alignment=None, semantic_relevance=None)
    for record in private_records:
        if record['evaluation'] is not None:
            record['evaluation'] = {
                'evidence_counts': record['evaluation']['evidence_counts'],
                'responsibility_evidence': {key: record['evaluation']['responsibility_counts'][key]
                                            for key in ('range_valid', 'range_total')},
                'manual_review': ['NO_PRIVATE_GOLD_ANNOTATION', 'CHECK_CLASSIFICATION_AND_SEMANTIC_RELEVANCE']}
    return {'report_version': 'model-comparison-1', 'model': model, 'prompt_version': PROMPT_VERSION,
            'configuration': config, 'operations': all_metrics, 'synthetic': public_part,
            'private': {'cases': private_records, 'metrics': private_metrics},
            'limits': ['Accuracy is scored on the 12 synthetic cases only, not the 3 private cases.',
                       'Exact evidence integrity does not establish semantic relevance.',
                       'Keep input files unchanged between model runs; provider variability is not controlled.',
                       'Contains private analysis text. Never publish or copy to public baselines.']}


def save_private_report(report, root):
    private_files(root)  # Reject a symlink root even when called separately.
    reports = root / 'reports'
    if reports.is_symlink() or not reports.resolve().is_relative_to(root.resolve()):
        raise ValueError('Unsafe private output')
    reports.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination = reports / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
                             + '_' + report['model'] + '.json')
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as output:
        output.write(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', choices=MODELS, required=True)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--allow-private-upload', action='store_true')
    args = parser.parse_args(argv)
    stage = 'selection'
    previous_logging = logging.root.manager.disable
    engine = None
    try:
        synthetic = synthetic_dataset()
        print(f'Architecture A / Prompt v{PROMPT_VERSION}; model=' + args.model)
        print('Synthetic cases: ' + ', '.join(CASE_IDS))
        print('Private pairs: 3; maximum HTTP attempts: 15; retries: 0; minimum start interval: 13s.', flush=True)
        if not args.live:
            paths = private_files(PRIVATE_ROOT)
            missing = [name for name, path in paths.items() if not path.is_file()]
            print('Offline preparation only: no documents read, DB access or HTTP calls.')
            print('Missing private files: ' + (', '.join(missing) if missing else 'none'))
            return 0
        stage = 'explicit_opt_in'
        if os.environ.get('RUN_GEMINI_EVALUATION') != '1' or not args.allow_private_upload:
            raise ValueError('Explicit private upload consent required')
        stage = 'private_inputs'
        private = private_dataset(PRIVATE_ROOT)
        stage = 'server_configuration'
        if not settings.gemini_api_key or not settings.gemini_api_key.get_secret_value().strip():
            raise ValueError('Gemini server key required')
        stage = 'isolated_database'
        candidate = validate_live_database(os.environ.get('EVALUATION_DATABASE_URL'))
        logging.disable(logging.CRITICAL)
        engine = create_engine(candidate, hide_parameters=True)
        with engine.connect() as connection:
            if connection.scalar(text('SELECT current_database()')) != candidate.database:
                raise ValueError('Evaluation database identity mismatch')
            if connection.scalar(text('SELECT version_num FROM alembic_version')) != 'call_limits':
                raise ValueError('Evaluation database revision mismatch')
        if 'llm_call_reservations' not in inspect(engine).get_table_names():
            raise ValueError('Evaluation database accounting unavailable')
        stage = 'execution'
        records, counter = [], CallCounter(15)
        with httpx.Client(timeout=httpx.Timeout(120, connect=10), follow_redirects=False) as client:
            paced = SpacedClient(CountingClient(client, counter))
            adapter = GeminiMatchLLM(paced,
                                    budget=PostgresCallBudget(sessionmaker(engine)), operation='cv_compare')
            adapter.model = args.model  # This evaluation instance only; never change server settings/.env.
            for dataset in (synthetic, private):
                for case in dataset.cases:
                    counter.phase = 'matching'
                    before_wait, before_intervals = paced.wait_seconds, len(paced.intervals)
                    record = run_case(case, dataset, adapter, counter, max_attempts=1)
                    operations = record['operations']
                    operations['wall_latency_seconds'] = operations['latency_seconds']
                    operations['pacing_wait_seconds'] = paced.wait_seconds - before_wait
                    operations['latency_seconds'] = max(0.0, operations['wall_latency_seconds']
                                                       - operations['pacing_wait_seconds'])
                    for request, interval in zip(operations['http_requests'],
                                                 paced.intervals[before_intervals:], strict=True):
                        request['start_interval_seconds'] = interval
                    records.append(record)
                    status = record['failure']['code'] if record['failure'] else 'completed'
                    print(f'[{len(records)}/15] {case.id}: {status}; '
                          f'{record["operations"]["latency_seconds"]:.2f}s; '
                          f'HTTP={record["operations"]["http_calls"]}', flush=True)
        stage = 'private_report'
        destination = save_private_report(comparison_report(synthetic, private, records, args.model), PRIVATE_ROOT)
        print('Report: evaluations/private/reports/' + destination.name)
        return 1 if any(record['failure'] for record in records) else 0
    except Exception:
        # Never serialize exceptions, document/response text, keys, headers or database URLs.
        print('Model evaluation stopped: ' + stage + '. Check private files, opt-in and isolated DB readiness.')
        return 2
    finally:
        try:
            if engine is not None:
                try:
                    engine.dispose()
                except Exception:
                    print('Evaluation database connection cleanup unavailable.')
        finally:
            logging.disable(previous_logging)


if __name__ == '__main__':
    raise SystemExit(main())
