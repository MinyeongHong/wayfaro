"""Explicit opt-in CLI. Only synthetic fixtures, never application sessions/jobs."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import os
import logging
import re
import time

import httpx
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.services.llm_budget import PostgresCallBudget
from app.services.matching.llm import MatchError
from app.services.matching.providers import create_match_llm, ensure_configured, provider_name
from app.services.matching.pipeline import PROMPT_VERSION, run_match
from app.workers.runner import retry_delay
from .evaluator import evaluate
from .reporting import actual_summary, console_summary, make_report, write_report
from .schemas import FIXTURES, document_text, load_dataset


def live_opt_in():
    # A Gemini-specific opt-in never authorizes sending documents to Claude.
    return (os.environ.get('RUN_LLM_EVALUATION') == '1'
            or os.environ.get('RUN_' + provider_name().upper() + '_EVALUATION') == '1')


class CallCounter:
    def __init__(self, maximum):
        self.maximum = maximum
        self.calls = 0
        self.usage = []
        self.requests = []
        self.phase = None

    def check(self):
        if self.calls >= self.maximum:
            raise MatchError('EVALUATION_CALL_LIMIT')


class CountingClient:
    """Count actual post attempts, including timeouts; adapter still reserves first."""
    def __init__(self, client, counter, provider="gemini"):
        self.client, self.counter, self.provider = client, counter, provider

    def post(self, *args, **kwargs):
        self.counter.check()
        self.counter.calls += 1
        started = time.perf_counter()
        detail = {'phase': self.counter.phase, 'http_status': None,
                  'error_type': None, 'token_usage': None}
        try:
            try:
                response = self.client.post(*args, **kwargs)
            finally:
                detail['latency_seconds'] = time.perf_counter() - started
            detail['http_status'] = response.status_code
            # Never retain raw provider output or headers; numeric usage metadata only.
            try:
                data = response.json()
                metadata = data.get('usage', {}) if self.provider == 'claude' else data.get('usageMetadata', {})
                keys = (('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens')
                        if self.provider == 'claude' else ('promptTokenCount', 'candidatesTokenCount',
                        'totalTokenCount', 'thoughtsTokenCount', 'cachedContentTokenCount'))
                usage = {key: metadata[key] for key in keys
                         if type(metadata.get(key)) is int and metadata[key] >= 0}
                if usage:
                    self.counter.usage.append(usage)
                    detail['token_usage'] = usage
            except (ValueError, TypeError, AttributeError):
                pass
            return response
        except httpx.ReadTimeout:
            detail['error_type'] = 'READ_TIMEOUT'
            raise
        except httpx.TimeoutException:
            detail['error_type'] = 'TIMEOUT'
            raise
        except Exception:
            detail['error_type'] = 'TRANSPORT_ERROR'
            raise
        finally:
            self.counter.requests.append(detail)



SAFE_CODES = {
    'LLM_INVALID_PROVIDER', 'LLM_NOT_CONFIGURED', 'LLM_INVALID_MODEL', 'LLM_REQUEST_TOO_LARGE', 'LLM_CALLS_DISABLED',
    'LLM_BUDGET_EXCEEDED', 'LLM_CONCURRENCY_LIMIT', 'LLM_BUDGET_UNAVAILABLE', 'LLM_INVALID_RESERVATION',
    'LLM_HTTP_ERROR', 'LLM_READ_TIMEOUT', 'LLM_TIMEOUT', 'LLM_NETWORK_ERROR', 'LLM_REFUSED',
    'LLM_INVALID_OUTPUT', 'LLM_INCOMPLETE', 'EVALUATION_CALL_LIMIT',
    'EVIDENCE_UNKNOWN_ID', 'EVIDENCE_WRONG_SOURCE', 'EVIDENCE_DUPLICATE_ID',
    'EVIDENCE_COUNT_INVALID', 'EVIDENCE_RANGE_MISMATCH', 'EVIDENCE_INPUT_TOO_LARGE',
    'EVIDENCE_MISMATCH', 'DUPLICATE_RESPONSIBILITY', 'DUPLICATE_REQUIREMENT', 'ASSESSMENT_COVERAGE', 'MATCH_WITHOUT_EVIDENCE',
}


def safe_failure(error):
    code = error.code if isinstance(error, MatchError) and error.code in SAFE_CODES else 'EVALUATION_INTERNAL_ERROR'
    kind = ('responsibility_structure' if code == 'DUPLICATE_RESPONSIBILITY' else
            'call_limit' if code == 'EVALUATION_CALL_LIMIT' else
            'evidence_validation' if code.startswith('EVIDENCE_') or code == 'MATCH_WITHOUT_EVIDENCE' else
            'requirement_structure' if code in ('DUPLICATE_REQUIREMENT', 'ASSESSMENT_COVERAGE') else
            'provider' if code.startswith('LLM_') else 'internal')
    return {'kind': kind, 'code': code,
            'stage': error.stage if isinstance(error, MatchError) and error.stage in ('extraction', 'comparison') else None,
            'http_status': error.http_status if isinstance(error, MatchError)
                           and type(error.http_status) is int and 100 <= error.http_status <= 599 else None}


def run_case(case, dataset, llm, counter, *, root=FIXTURES, max_attempts=1, sleep=time.sleep):
    cv = document_text(dataset.documents[case.cv], root)
    jd = document_text(dataset.documents[case.jd], root)
    started = time.perf_counter()
    before_calls, before_usage = counter.calls, len(counter.usage)
    attempts = 0
    errors = []
    result = None
    for attempt in range(1, max_attempts + 1):
        attempts = attempt
        try:
            result = run_match(cv, jd, llm, before_call=counter.check)
            break
        except Exception as error:
            errors.append(safe_failure(error))
            if not isinstance(error, MatchError) or not error.retryable or attempt == max_attempts:
                break
            # Same bounded full-pipeline retry/backoff as the Worker, no extra judge calls.
            sleep(retry_delay(attempt, error.retry_after))
    elapsed = time.perf_counter() - started
    evaluation = evaluate(case, result, cv, jd) if result is not None else None
    return {'case_id': case.id, 'category': case.category, 'cv_ref': case.cv, 'jd_ref': case.jd,
            'expectation_scope': case.scope,
            'expected': [{'id': item.id, 'requirement': item.requirement, 'status': item.expected_status,
                          'importance': item.importance, 'jd_anchors': item.jd_quotes, 'notes': item.notes} for item in case.expected],
            'actual': actual_summary(result) if result is not None else None,
            'evaluation': evaluation, 'failure': errors[-1] if result is None else None,
            'attempt_errors': errors,
            'operations': {'attempts': attempts, 'retries': max(attempts - 1, 0),
                'http_calls': counter.calls - before_calls,
                'http_requests': counter.requests[before_calls:],
                'latency_seconds': elapsed,
                'token_usage': counter.usage[before_usage:] or None}}


def select_cases(dataset, case_ids, categories, maximum):
    known_ids = {case.id for case in dataset.cases}
    known_categories = {case.category for case in dataset.cases}
    if set(case_ids) - known_ids or set(categories) - known_categories:
        raise ValueError('Unknown case or category')
    selected = [case for case in dataset.cases if (not case_ids or case.id in case_ids)
                and (not categories or case.category in categories)]
    if not selected or len(selected) > maximum:
        raise ValueError('Empty selection or selected cases exceed maximum; select explicitly')
    return selected


def validate_live_database(url):
    if not url:
        raise ValueError('EVALUATION_DATABASE_URL must identify an isolated migrated evaluation database')
    candidate, development = make_url(url), make_url(settings.database_url)
    if (candidate.drivername != 'postgresql+psycopg'
            or not re.fullmatch(r'wayfaro_eval_[a-z0-9_]+', candidate.database or '')
            or candidate.database == development.database
            or candidate.query):
        raise ValueError('Live evaluation requires a dedicated wayfaro_eval_* PostgreSQL database without query overrides')
    return candidate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--dataset', choices=['baseline', 'focused', 'full'], default='baseline')
    parser.add_argument('--case-id', action='append', default=[])
    parser.add_argument('--category', action='append', default=[])
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--max-cases', type=int, default=3)
    parser.add_argument('--max-http-calls', type=int, default=6)
    parser.add_argument('--max-attempts', type=int, default=1)
    args = parser.parse_args(argv)
    if not (1 <= args.repeats <= 10 and 1 <= args.max_cases <= 100
            and 1 <= args.max_http_calls <= 600 and 1 <= args.max_attempts <= 3):
        parser.error('Execution limits out of bounds')
    try:
        dataset = load_dataset()
        if args.dataset in ('focused', 'full'):
            focused = load_dataset(FIXTURES / 'prompt_v4')
            if args.dataset == 'focused':
                dataset = focused
            else:
                if dataset.documents.keys() & focused.documents.keys() or {c.id for c in dataset.cases} & {c.id for c in focused.cases}:
                    raise ValueError('Conflicting dataset references')
                dataset.documents.update(focused.documents)
                dataset.cases.extend(focused.cases)
                dataset.dataset_version += '+' + focused.dataset_version
        counts = {'cases': len(dataset.cases), 'requirements': sum(len(case.expected) for case in dataset.cases),
                  'documents': len(dataset.documents), 'categories': dict(Counter(c.category for c in dataset.cases))}
        print(f'Validated dataset {dataset.dataset_version}: {counts["cases"]} cases, {counts["requirements"]} requirements.')
        config = {'dataset': args.dataset, 'mode': 'live' if args.live else 'fixture_validation',
                  'case_ids': args.case_id, 'categories': args.category, 'repeats': args.repeats,
                  'max_cases': args.max_cases, 'max_http_calls': args.max_http_calls,
                  'max_attempts': args.max_attempts, 'pipeline': 'single',
                  'prompt_version': PROMPT_VERSION}
        records = []
        model = None
        if args.live:
            if not live_opt_in():
                raise ValueError('Live calls require explicit opt-in for the selected provider')
            selected = select_cases(dataset, args.case_id, args.category, args.max_cases)
            upper = len(selected) * args.repeats * args.max_attempts
            config['estimated_max_http_calls'] = min(upper, args.max_http_calls)
            print(f'Maximum HTTP attempts: {min(upper, args.max_http_calls)} (uncapped plan: {upper}).', flush=True)
            ensure_configured()
            config['provider'] = provider_name()
            candidate = validate_live_database(os.environ.get('EVALUATION_DATABASE_URL'))
            # Explicit database only. No creation, migration, reset, stamping or development fallback.
            previous_logging = logging.root.manager.disable
            logging.disable(logging.CRITICAL)
            engine = None
            try:
                engine = create_engine(candidate, hide_parameters=True)
                with engine.connect() as connection:
                    if connection.scalar(text('SELECT current_database()')) != candidate.database:
                        raise ValueError('Evaluation database identity mismatch')
                    if connection.scalar(text('SELECT version_num FROM alembic_version')) != 'call_limits':
                        raise ValueError('Evaluation database must have call_limits revision')
                if 'llm_call_reservations' not in inspect(engine).get_table_names():
                    raise ValueError('Evaluation database must already have the call_limits migration')
                counter = CallCounter(args.max_http_calls)
                with httpx.Client(timeout=httpx.Timeout(120, connect=10), follow_redirects=False) as client:
                    adapter = create_match_llm(CountingClient(client, counter, provider_name()),
                        budget=PostgresCallBudget(sessionmaker(engine)), operation='cv_compare')
                    model = adapter.model
                    total = len(selected) * args.repeats
                    for index, case in enumerate(selected):
                        for repeat in range(args.repeats):
                            position = index * args.repeats + repeat + 1
                            print(f'[{position}/{total}] {case.id} started (single)', flush=True)
                            counter.phase = 'matching'
                            record = run_case(case, dataset, adapter, counter,
                                              max_attempts=args.max_attempts)
                            record['repeat'] = repeat + 1
                            records.append(record)
                            state = 'completed' if record['failure'] is None else record['failure']['code']
                            print(f'[{position}/{total}] {case.id} {state}; '
                                  f'total={record["operations"]["latency_seconds"]:.2f}s; '
                                  f'HTTP={record["operations"]["http_calls"]}', flush=True)
                            for request in record['operations']['http_requests']:
                                status = request['http_status'] if request['http_status'] is not None else request['error_type']
                                print(f'  HTTP status={status}; latency={request["latency_seconds"]:.2f}s', flush=True)
            finally:
                try:
                    if engine is not None:
                        engine.dispose()
                finally:
                    logging.disable(previous_logging)
        report = make_report(dataset, records, config, model)
        report['dataset_counts'] = counts
        destination = FIXTURES.parent / 'reports' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
        write_report(report, destination)
        print(console_summary(report))
        print('Report: evaluations/reports/' + destination.name)
        return 1 if any(record['failure'] for record in records) else 0
    except Exception:
        # Do not print exception text: it may contain a DB URL, provider body or validation input.
        print('Evaluation stopped: check fixture validity, explicit opt-in, selection, configuration and isolated DB readiness.')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
