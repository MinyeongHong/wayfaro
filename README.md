# Wayfaro

**English** | [한국어](README.ko.md)

Private, evidence-based CV and job description comparison.

Paste a CV and a job description, review the current external-AI consent policy,
then explicitly consent to a temporary comparison. No signup, upload or permanent
CV storage is provided. The interface is English. React/TypeScript/Vite, FastAPI,
SQLAlchemy and PostgreSQL are the only application infrastructure.

## Scope and result semantics

A single call to the selected LLM provider extracts all JD career requirements independently of CV relevance,
then classifies each requirement and selects supporting or related CV evidence.
Results distinguish `MATCHED` and `UNVERIFIED`: unverified means the CV does not
establish the requirement, not that the person lacks the skill. Responsibilities are
extracted separately with JD evidence only, without matching or importance. Generic
suggestions, confirmation questions and generated rationales are not part of new results.
CV_GAP/SKILL_GAP are never confirmed.
There is no aggregate score. Work eligibility remains `NOT_ASSESSED`.

Pydantic validates results locally. Evidence must match exact original text and
Unicode code-point positions. Incorrect offsets can be repaired only when the exact
quote occurs once; correct offsets may identify repeated quotes. Absent, altered or
ambiguously located quotes are rejected. Gemini's transmission schema omits `maxItems`
only; local Pydantic limits remain enforced.

## Database transition — read before starting

The current migration chain is `cv_initial` → `call_limits` (head).
`cv_initial` creates `background_jobs`, `analysis_sessions` and `cv_match_analyses`;
`call_limits` adds request-frequency and LLM-call accounting tables.

The earlier Discovery migration history was replaced and is **incompatible with
old Discovery databases**. Do not upgrade or stamp an old schema to conceal this
mismatch. Existing compatible development databases should be retained; no reset
is required for the single-call engine or prompt version 7.

Any database deletion or recreation requires separate approval identifying the
PostgreSQL instance, database, connected clients and deletion scope. Do not remove
other databases or Docker volumes. Old Discovery job compatibility is not supported.
Repository history is the recovery source for the old code/schema.

For a new installation with a compatible empty database, start the stack:

```sh
docker compose up --build
```

Frontend: http://localhost:5173 · API docs: http://localhost:8000/docs.
Compose retains the existing development DB identifiers; do not run `down -v`.
For manual startup, use a project-local virtual environment and a compatible DB:

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
# Set DATABASE_URL before these commands. Never target the old development schema.
cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/uvicorn app.main:app --reload
# In another terminal, same backend directory and environment:
../.venv/bin/python -m app.workers.runner
```

Use Node.js 22 for the frontend (`npm ci`, `npm run dev` in `frontend/`).

## Configuration

See `.env.example`. Backend settings are loaded from environment variables and a
`.env` in the backend process's working directory. Compose reads root environment
values and forwards server settings. Configure API and worker consistently.

- `DATABASE_URL`: compatible PostgreSQL database.
- `LLM_PROVIDER`: `claude` (default) or `gemini`. Configure API and worker identically.
- `GEMINI_API_KEY`, `GEMINI_MODEL`: Gemini server-only credentials/model.
- `CLAUDE_API_KEY`, `CLAUDE_MODEL`: Claude server-only credentials/model; use `claude-haiku-5-5`.
  Never place either key in `VITE_*`. Missing configuration fails closed; no provider fallback.
  Claude uses native structured JSON with thinking explicitly disabled. Only its transmission
  schema omits unsupported constraints; local Pydantic and evidence limits remain unchanged.
- `CV_MATCH_RETENTION_HOURS`: temporary document/result retention, default 24, range 1–168.
- `CV_MATCH_COOKIE_SECURE`: default true; use false only for local HTTP testing.
- `CV_MATCH_ALLOWED_ORIGINS`: JSON array of exact trusted frontend origins.
- `CV_MATCH_SESSION_LIMIT`: active analyses per anonymous session, default 10.
- `CV_MATCH_GLOBAL_PENDING_LIMIT`: pending/processing capacity, default 100.
- `CV_MATCH_GLOBAL_DAILY_LIMIT`: submissions per rolling day, default 200.
- `VITE_API_URL`: frontend API base URL, no secrets.

## API and ownership

| Endpoint | Contract |
| --- | --- |
| `GET /api/v1/health` | Health status |
| `GET /api/v1/analyses/policy` | Current consent, provider policy and limits |
| `POST /api/v1/analyses` | `{cv_text, jd_text, consent: true, policy_version}`; HTTP 202 |
| `GET /api/v1/analyses/{analysis_id}` | Owned status, expiry, result or safe error |
| `DELETE /api/v1/analyses/{analysis_id}` | Owned deletion with CSRF; HTTP 204 |
| `GET /api/v1/tasks/{task_id}` | Owned analysis task state and attempt information |

POST returns `analysis_id`, `task_id`, `status`, `status_url`, `expires_at`,
`csrf_token`. Use the policy's current version; never assume a stale version.
The initial POST establishes an anonymous HttpOnly session cookie and a separate
CSRF cookie. Existing-session POST and DELETE require `X-CSRF-Token`; GET does not.
Cookies must be included in requests. Origin checks apply to mutations. Missing,
expired and other-owner analyses are not exposed. See `/docs` for complete schemas.

The browser keeps documents, results and identifiers in memory only. It does not
put them in URLs, browser storage, logs or analytics. An ambiguous POST response is
never automatically resent. Users can resume GET polling or explicitly start over.

## Privacy and worker behavior

Consent is required before sending documents to the selected Gemini or Claude API.
The policy endpoint names the active provider. Switching providers requires new consent;
queued requests with the previous provider's policy fail with `CONSENT_RENEWAL_REQUIRED`
before transmission. Existing results remain readable/deletable across provider changes. Deletion from
Wayfaro cannot retract content already sent to the provider; review the policy URL
returned by the policy endpoint. No real provider call is needed for ordinary tests.

Temporary texts and results are stored in PostgreSQL until deletion/expiry. Expired
analyses are immediately unavailable; the worker periodically removes their private
data (normally checked every 60 seconds while running). Anonymous sessions last up
to seven days. Sanitized queue records can remain for state/budget accounting.
Database backups and provider retention require their own operational policies.

The PostgreSQL worker supports `cv_compare`. `SKIP LOCKED` distributes claims.
A 300-second lease is renewed every 30 seconds. Task tokens and DB wall-clock expiry
are checked before result persistence and completion. Failures retry within the
attempt limit, with exponential backoff starting at five seconds, capped at one hour.
`Retry-After` can extend this up to 24 hours. Unknown task types fail terminally.
No Redis, Celery or legacy task handlers are present.

LLM diagnostics expose only safe codes, numeric HTTP status and the failing
`extraction`/`comparison` validation stage when known. A single provider call failure
does not falsely attribute a substage. ReadTimeout is distinct from HTTP errors. Provider
response bodies, authentication headers, documents and keys are never diagnostic
content. HTTP 400 alone does not prove a particular schema incompatibility.

## Verification

From the repository root, run against an **independent disposable PostgreSQL 16
instance**, never the development database. For example, create a container with
no development volume mounted:

```sh
wayfaro_test_container=$(docker run --rm -d \
  --tmpfs /var/lib/postgresql/data:rw \
  -e POSTGRES_USER=wayfaro_test -e POSTGRES_PASSWORD=local-test-only \
  -e POSTGRES_DB=wayfaro_test -p 127.0.0.1:55432:5432 postgres:16-alpine)
docker exec "$wayfaro_test_container" pg_isready -U wayfaro_test -d wayfaro_test
# Wait for readiness before testing.
TEST_DATABASE_URL=postgresql+psycopg://wayfaro_test:local-test-only@127.0.0.1:55432/wayfaro_test \
  RUN_GEMINI_SMOKE=0 PYTHONPATH=backend .venv/bin/python -m pytest -q -rs backend/tests
.venv/bin/ruff check backend/app backend/tests backend/evaluations --select E4,E7,E9,F
docker stop "$wayfaro_test_container"
```

Each PostgreSQL test uses a unique schema and removes only that schema. Migration
tests use the real Alembic command environment, check head/version metadata, repeat
upgrade, downgrade and re-upgrade. Offline tests compare generated DDL and indexes.
Without `TEST_DATABASE_URL`, PostgreSQL tests skip and cannot be reported as passed.

```sh
cd frontend
npm ci
npm test
npm run typecheck
npm run build
```

`test_match_live.py` is a separate opt-in synthetic Gemini smoke test, skipped unless
`RUN_GEMINI_SMOKE=1` and provider configuration are explicitly supplied. It must not
be enabled without approval. Default tests use mock LLMs and mock HTTP transports.

## Reading the code

Backend paths are relative to `backend/app/`. Start with `models/core.py`,
`api/analysis.py`, `services/matching/schemas.py`, matching `storage.py`,
`workers/runner.py`, matching `worker.py`, `pipeline.py`, `llm.py` and `privacy.py`.

For the frontend, start with `frontend/src/App.tsx`, then follow
`features/analysis/pages/AnalysisPage.tsx`, `hooks/useAnalysis.ts`,
`controllers/analysisController.ts`, `state/analysisState.ts`,
`repositories/analysisRepository.ts`, `models/analysisTypes.ts`,
`utils/analysisText.ts` and `components/AnalysisResults.tsx`.
See the [frontend reading guide (Korean)](frontend/README.md).

## Recorded verification — 2026-11-27

- User-run backend suite including isolated PostgreSQL integration: **256 passed,
  1 skipped**.
- Agent environment: backend **215 passed, 42 skipped**. Forty-one PostgreSQL tests
  required a dedicated `TEST_DATABASE_URL`; the other skip was the live Gemini test.
- Frontend: **57 passed**; TypeScript, Vite production build, Ruff and
  `git diff --check` passed.
- Existing deprecation warnings concern FastAPI/Starlette TestClient and Alembic
  configuration. These are recorded results, not tests rerun for this translation.

### Single-call Evidence ID analysis (prompt version 7)

New analyses use Python-generated, request-local `cv_…` and `jd_…` evidence units.
The selected provider extracts requirements and selects IDs; it does not generate source quotations
or character offsets. Python resolves IDs to exact original slices and runs the
existing evidence verifier before publishing any result. New results use
`schema_version: "2"` / `prompt_version: "7"`; the existing responsibilities and
no-suggestions/no-rationale contract is unchanged. Schema 2 / prompts 4, 5 and 6 remain readable. Exact `start/end/quote` is retained internally and in the API,
but offsets are hidden in the UI. Legacy schema 1 / prompt versions 1–3 remain readable. Production and evaluation both
call the same `run_match()` engine, without replay or a separate evaluation prompt.
Related CV evidence may accompany UNVERIFIED, but does not establish a match.
Unrelated evidence is not required; an empty evidence list remains valid for UNVERIFIED.

Units follow original lines. Blank lines and explicit bullets start structural
blocks; wrapped lines retain the block relationship. Lines longer than 1,200 Python
code points split near whitespace or at the bound. No normalization, whitespace
compression or line-ending changes are applied, and non-whitespace source coverage
is checked. Repeated text receives distinct position-based IDs. `block_id` is only
structural context, not verified company/project/role ownership. Irregular copied
PDF text may still have ambiguous reading order. No PDF parser is included.

Unknown, wrong-source, duplicate and excess evidence references fail the attempt.
Safe diagnostics use fixed codes: `EVIDENCE_UNKNOWN_ID`, `EVIDENCE_WRONG_SOURCE`,
`EVIDENCE_DUPLICATE_ID`, `EVIDENCE_COUNT_INVALID`, `EVIDENCE_RANGE_MISMATCH` and
`EVIDENCE_INPUT_TOO_LARGE`; serialized provider request overflow retains
`LLM_REQUEST_TOO_LARGE`. Documents, quotes, offsets and model responses are never
included in these errors. Existing bounded retries and external-call budgets apply.

Exact provenance does not establish semantic correctness: a valid ID may still be
irrelevant, requirements may be misread, and separate experiences may be incorrectly
combined by the model. Multilingual mock tests verify contracts and source handling,
not actual Gemini judgment. Clarification and tailoring are not implemented. Future tailoring should use the entire
original JD as well as extracted requirements and responsibilities. See the
[analysis architecture](docs/analysis-engine.md).


### Evaluation baselines (Prompt v3/v4)

Prompt version 3 is the preserved historical baseline; current analysis uses v7.
Private v7 live evaluations have been conducted. Their data and reports remain private;
no validated public v7 baseline or improvement in semantic accuracy has been established.
Focused and Full v4 live runs are preserved, with separate original/new case populations and known semantic failures. Aggregate scores across different datasets do not establish improvement. Production
and evaluation use the same `run_match()`. The 2026-11-27 v3 and 2026-12-03 v4 live runs and their
limitations are summarized in [the evaluation baseline notes](backend/evaluations/README.md#prompt-v4-baseline).
This baseline is not a guarantee of semantic accuracy or provider availability.

MATCHED is an analysis judgment, not factual authorization to add experience to a future tailored CV. Original or explicitly confirmed experience and user review remain necessary.

Prompt v7 is based on v5 with extraction-policy changes only: preserve concrete work capabilities and factual experience contexts, and exclude subjective claims. The [v6 expectation-policy review](backend/evaluations/PROMPT_V6_REVIEW.md) is historical and is not v7 gold annotation. No v7 live semantic improvement has been established.


## Active provider checkpoint

Claude Haiku 5.5 (`claude-haiku-5-5`) is now the active default. Gemini remains
available through explicit `LLM_PROVIDER=gemini` selection, without automatic fallback.
Prompt v7, schema v2, architecture A and the single-call engine are unchanged.
The user confirmed a successful Claude smoke test. Local private reports also record
four completed evaluations: one HTTP call per case, no retries, with Prompt v7 and
schema v2. Private inputs, evidence and reports remain Git-ignored and are not published.
These checks confirm execution on the tested inputs, not semantic accuracy gains or
a validated public Claude baseline. No additional live calls were made for this checkpoint.
API and worker must use the same provider; a provider change requires fresh consent.
