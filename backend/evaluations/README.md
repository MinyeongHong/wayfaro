# Wayfaro Matching Evaluation

[English](#english) | [한국어](#한국어)

---

## English

A synthetic-data-only evaluation tool that executes the same `app.services.matching.pipeline.run_match()` used in production.

Prompt version 3 extracts JD requirements and compares them against a CV in a single Gemini call. There are no separate evaluation prompts, replay mechanisms, A/B engines, or `--pipeline` selection options.

Worker, Queue, and Polling are not executed during evaluation. The production architecture remains unchanged.

**Do not use real user data.**

### 1. Structure and Dataset

- `schemas.py`: Fixture contracts, safe path and reference validation, and unique source anchor validation.
- `evaluator.py`: Source-range-based requirement alignment and classification/evidence evaluation. No LLM judge.
- `runner.py`: Shared engine execution, explicit opt-in, budget enforcement, HTTP call limits, and latency/progress/retry instrumentation.
- `reporting.py`: Console and JSON reporting, including numerators, denominators, and null/N/A handling.
- `fixtures/dataset.json`: Dataset 1.0.0 and references to shared documents and expected assessments.
- `fixtures/atomic/atomic_cases.json`: Executable representation of the original E01–E20 cases.
- `reports/`: Generated JSON reports are excluded from Git. Historical reports are preserved, and only `.gitkeep` is tracked.

The dataset contains 23 cases and 56 expected requirements:

- Three full JD cases containing 11, 11, and 14 requirements.
- Twenty atomic cases.
- English and Korean full-stack JDs sharing the same expected assessments.

The original CVs, JDs, expected assessments, and atomic fixtures remain unchanged. Increment the dataset version whenever expected assessments or anchors are modified.

### 2. Matching Engine and Result Semantics

The engine sends the same Evidence Units once and receives a single response containing both extraction and comparison results.

Python validates:

- Evidence ID existence, source, uniqueness, and count.
- Exact source ranges.
- Assessment coverage for each extracted requirement.

The public `schema_version: "1"` and `start/end/quote` contracts remain unchanged. Results record `prompt_version: "3"`.

Previous prompt versions 1 and 2 remain supported for retrieval and evaluation. Historical experiment identifiers retain their original meaning.

The prompt instructs the model to extract all JD requirements independently of their relevance to the CV or whether they are satisfied.

It preserves:

- Required, preferred, and unspecified importance.
- AND/OR conditions.
- Required proficiency levels and experience duration.
- Original requirement language.

UNVERIFIED does not mean that the candidate lacks the skill.

Related experience may be selected as evidence without promoting the assessment to MATCHED. Irrelevant evidence must not be forced into the result.

Experience across different companies, projects, or periods must not be combined into unsupported claims. Experience must not be fabricated.

Exact source-range validation does not guarantee semantic correctness.

### 3. Evaluation Methodology and Denominators

MATCHED is treated as the positive class.

TP, TN, FP, FN, Accuracy, Precision, Recall, and F1 are calculated only for requirements that:

- Belong to completed cases.
- Are uniquely aligned.
- Contain valid evidence.

Provider failures and alignment failures are not counted as false negatives.

#### Requirement Alignment

Expected JD quote ranges are aligned with actual JD evidence rather than generated IDs or exact generated sentence matches.

Automatic alignment requires a one-to-one relationship and complete coverage of the expected anchor.

Merged, split, partial, or multiple candidate alignments require manual review.

A missing requirement is an expected item with no alignment candidate.

`unaligned_additions` are not automatically classified as hallucinations. Responsibilities in full JDs are not exhaustively represented in the expected qualifications, so their scope requires manual review.

Importance is evaluated only for uniquely aligned requirements with explicit expected importance. Arbitrary importance labels are not assigned to atomic cases.

Semantic preservation of AND/OR conditions, duration, proficiency levels, and experience attribution requires manual review.

#### Evidence Evaluation

Evidence ranges are checked exactly for every occurrence, including evidence reused in suggestions.

Primary evidence coverage, related evidence coverage, and weak-only selection are evaluated only for uniquely aligned requirements with explicit evidence annotations.

These include:

- E11: Primary and weak evidence.
- E19: Expected empty evidence.
- E20: Related evidence.

The descriptive related-evidence annotation in E02 does not exactly match the source text and is not modified arbitrarily.

Requirements without expected evidence annotations are reported as N/A or require manual review.

#### Operational Evaluation

Operations metrics use all selected case repetitions as their denominator.

The runner records:

- Completion rate and failure categories.
- Actual HTTP attempts, including timeouts.
- Total processing time.
- Per-request HTTP latency.
- Numeric token usage when provided.

Total processing time includes engine execution and database budget operations but excludes evaluator scoring time.

HTTP latency measures the duration of the POST request until a complete response or exception. Budget reservation and validation time are excluded.

Zero denominators are represented as null/N/A.

Provider failures, alignment failures, false positives/negatives, and extraction omissions must be examined separately.

### 4. Offline Evaluation

Run from `backend/`.

No external API calls or database connections are required.

```bash
RUN_GEMINI_SMOKE=0 PYTHONPATH=. ../.venv/bin/python -m evaluations.runner

RUN_GEMINI_SMOKE=0 PYTHONPATH=. ../.venv/bin/pytest -q \
  tests/test_evaluation.py tests/test_single_match.py tests/test_evidence_units.py
```

The default CLI execution performs fixture validation only. It generates a report with zero external calls and N/A quality metrics.

Mock tests validate verification and instrumentation contracts. They do not establish the semantic accuracy of the actual model.

### 5. Live Evaluation

Live evaluation requires explicit user approval.

It uses the existing server configuration:

- `GEMINI_API_KEY`
- `GEMINI_MODEL`
- A dedicated `EVALUATION_DATABASE_URL`

The evaluation database must satisfy the following conditions:

- Database name starts with `wayfaro_eval_`.
- Driver is `postgresql+psycopg`.
- The actual database name, `call_limits` migration revision, and budget tables match the expected configuration.

Database names matching the development database and URL query overrides are rejected.

The runner does not create, migrate, or reset databases. It writes only non-content budget records to the evaluation database.

To evaluate the entire dataset without retries, with a maximum of 23 HTTP calls:

```bash
RUN_GEMINI_EVALUATION=1 PYTHONPATH=. ../.venv/bin/python - <<'PY'
import os
import sys
from dotenv import load_dotenv

load_dotenv('../.env', override=False)
os.execv(sys.executable, [
    sys.executable, '-m', 'evaluations.runner', '--live',
    '--repeats', '1', '--max-cases', '23',
    '--max-attempts', '1', '--max-http-calls', '23',
])
PY
```

Both `--live` and `RUN_GEMINI_EVALUATION=1` are required.

The previous `--pipeline single` option has been removed.

Repeated `--case-id` and `--category` options and their intersection filtering remain supported.

Default limits:

| Option | Default |
|---|---:|
| `--max-cases` | 3 |
| `--repeats` | 1 |
| `--max-attempts` | 1 |
| `--max-http-calls` | 6 |

Selections exceeding the configured limits are rejected rather than silently truncated.

The maximum expected number of HTTP calls is calculated as the smaller of:

- Cases × repetitions × attempts.
- The configured HTTP call cap.

This value is displayed before execution.

The runner reports case start/end events, safe failure codes, and per-request HTTP status and latency.

#### Budget Enforcement and Retries

The existing `PostgresCallBudget` reserves budget before each actual external attempt.

Failed requests and timeouts are not refunded. Budget exhaustion is not retried.

When retries are explicitly enabled, retryable failures use the same backoff and Retry-After handling as the production Worker.

The default evaluation configuration uses one attempt per case.

Under normal execution, each pipeline attempt makes one HTTP call.

With a per-minute limit of 20 calls, some requests may be blocked during a rapid 23-case execution.

The runner does not reset or automatically increase budgets.

Evaluation database budgets are not aggregated with production database budgets or provider-account-wide limits.

### 6. Reports and Limitations

JSON reports include:

- Dataset, model, prompt, and schema versions.
- Execution configuration.
- Expected and actual results.
- Evaluation metrics.
- Errors and manual review items.

`cases[].operations.http_requests` contains per-request instrumentation and available token usage.

Reports do not include:

- Full CV text.
- Evidence quotes.
- Free-form rationale.
- Raw provider responses.
- API keys.
- Database URLs.

Normalized generated requirement text and expected JD anchors are included for manual review of synthetic data.

Library logs are suppressed during live evaluation and restored afterward. Raw exception bodies are not printed.

#### Exit Codes

| Code | Meaning |
|---|---|
| `0` | Fixture validation or all selected executions completed |
| `1` | One or more case execution failures |
| `2` | Configuration or preparation error |

An exit code of `0` does not indicate that quality criteria have been satisfied. False positives, false negatives, and manual review items may still exist.

Korean JD preferred-requirement omissions, missing related evidence, semantic evidence suitability, and cross-experience attribution risks must be evaluated against the current prompt.

Performance from previous evaluation reports does not automatically transfer to prompt version 3.

### 7. Prompt v3 Baseline — 2026-11-27

The current baseline uses:

| Component | Version |
|---|---|
| Engine | Shared single-call `run_match()` |
| Prompt | 3 |
| Schema | 1 |
| Model | `gemini-3.1-flash-lite` |
| Dataset | 1.0.0 |

The following results were obtained by directly comparing two stored reports without making additional external calls.

Both executions used 23 cases, one repetition, one attempt, and an HTTP cap of 23. Neither execution used retries.

- Run 1: `reports/20261127T163540604717Z.json`
- Run 2: `reports/20261127T165044439096Z.json`

| Metric | Run 1 | Run 2 |
|---|---|---|
| Completion rate | 21/23 (91.30%) | 20/23 (86.96%) |
| TP / TN / FP / FN | 23 / 30 / 0 / 1 | 23 / 30 / 0 / 0 |
| Accuracy | 53/54 (98.15%) | 53/53 (100%) |
| Precision | 23/23 (100%) | 23/23 (100%) |
| Recall | 23/24 (95.83%) | 23/23 (100%) |
| JD anchor alignment coverage | 54/54 (100%) | 53/53 (100%) |
| Exact evidence range matches | 178/178 | 187/187 |
| E11 primary / weak-only | 1/1 / 0/1 | 1/1 / 0/1 |
| E20 related evidence selection | 0/1 | 0/1 |
| HTTP 503 / ReadTimeout | 1 / 1 | 3 / 0 |
| HTTP calls | 23 | 23 |
| Total case processing time | 278.18s | 90.61s |
| Median HTTP latency | 2.29s | 2.42s |
| HTTP latency range, including failures | 0.97–120.01s | 0.56–19.16s |

#### Metric Interpretation

Classification and extraction metrics are conditional on completed and aligned requirements. Their denominators therefore differ from the full dataset of 56 expected requirements.

Requirements excluded because of provider failures are not counted as extraction omissions or false negatives.

Evidence range counts include occurrences reused in suggestions and do not establish semantic validity.

#### Observed Cases

- A08 and A09 were extracted from the Korean JD in both executions.
- No missing or unaligned expected anchors were observed in completed cases.
- E04, involving emotional-state classification experience, was incorrectly classified as UNVERIFIED in Run 1, resulting in one false negative.
- E04 failed with HTTP 503 in Run 2, so the false negative cannot be considered resolved.
- E20 was correctly classified as UNVERIFIED in both executions, but the related Firebase Functions evidence was not selected.
- E19's expected empty evidence and E11's annotated primary evidence selection matched expectations in both executions.

#### Provider Failures and Latency

Run 1 encountered:

- E01: ReadTimeout.
- E02: HTTP 503.

Run 2 encountered:

- E04: HTTP 503.
- E06: HTTP 503.
- E15: HTTP 503.

The same Korean JD case took 78.70 seconds in Run 1 and 4.47 seconds in Run 2.

E11 took 2.78 seconds and 19.19 seconds, respectively.

The reports establish observed status codes and latency, but they do not identify whether provider load, model inference, or network conditions caused the variation.

Two short evaluation runs are insufficient to generalize model quality or service reliability.

#### Baseline Limitations

JD omission prevention and related evidence selection depend on semantic model behavior and are not deterministically guaranteed.

Remaining limitations include:

- The unresolved E04 classification error.
- Missing related evidence in E20.
- Provider failures and long response times.
- Requirements without expected evidence annotations.
- Manual verification of AND/OR conditions, duration, and experience attribution.

The prompt, model, fixtures, and historical reports remain unchanged during baseline finalization.

### 8. Local Service Verification

The following commands are intended for manual execution.

Container restarts and additional Gemini calls are not performed as part of the baseline review.

With the existing database running, rebuild and recreate only the API and Worker services.

```bash
cd /Users/min/wayfaro

docker compose build api worker
docker compose up -d --no-deps --force-recreate api worker
docker compose ps db api worker

curl --fail --silent --show-error \
  http://localhost:8000/api/v1/health
```

`--no-deps` prevents recreation or execution of the database and migration services.

No new migration is required.

Do not run `down -v`, delete volumes, reset the database, or stamp migration revisions.

Existing queued jobs may be processed after the Worker restarts.

When using local Vite, refresh the browser to load the current frontend source.

When using the Docker frontend, rebuild and recreate only that service:

```bash
docker compose build frontend
docker compose up -d --no-deps --force-recreate frontend
```

#### Browser Verification Checklist

Browser verification may generate additional external API calls. Use synthetic documents only.

- [ ] Access the application through the same host and an existing allowed Origin. Verify GET policy returns 200 and consent is required.
- [ ] Verify one submission produces one POST request with a 202 response.
- [ ] Verify anonymous session cookies persist and POST requests from existing sessions include the CSRF header.
- [ ] Verify ambiguous submission outcomes do not trigger automatic resubmission.
- [ ] Verify GET polling continues after pending or processing responses.
- [ ] Verify `Status check interrupted` does not appear immediately after a valid pending response.
- [ ] Verify retrying states are distinguishable from terminal failures.
- [ ] Verify completed responses contain `prompt_version: "3"` and `schema_version: "1"`, and render correctly.
- [ ] Verify automatic polling stops after completion or terminal failure.
- [ ] Verify UNVERIFIED and related evidence are not presented as confirmed matches or skill deficiencies.
- [ ] Compare CV and JD evidence against the original documents.
- [ ] Verify no aggregate score, confirmed gap, or employment eligibility assessment is displayed.
- [ ] Verify documents and results are not retained in the URL, localStorage, or sessionStorage.
- [ ] Verify sensitive information is not printed to the console.
- [ ] Verify deletion dialog focus and Escape behavior.
- [ ] Verify DELETE includes CSRF protection, returns 204, and clears inputs and results.
- [ ] Verify a subsequent GET returns 404.
- [ ] Verify deletion failures preserve the result and analysis handle.
- [ ] Verify in-memory cleanup on refresh and page exit.

---

## 한국어

Production과 동일한 `app.services.matching.pipeline.run_match()`를 실행하는 합성 데이터 전용 평가 도구입니다.

Prompt version 3은 한 번의 Gemini 호출로 JD 요구사항을 추출하고 CV와 비교합니다. 별도의 평가용 prompt, replay, A/B 엔진, `--pipeline` 선택 옵션은 없습니다.

Worker, Queue, Polling은 평가에서 실행하지 않으며 운영 아키텍처는 그대로 유지합니다.

**실제 사용자 데이터 사용 금지.**

### 1. 구조와 Dataset

- `schemas.py`: Fixture 계약, 안전한 경로 및 참조 검증, 고유 원문 anchor 검증.
- `evaluator.py`: 원문 범위 기반 요구사항 연결, classification/evidence 평가. LLM judge 없음.
- `runner.py`: 공통 엔진 실행, 명시적 opt-in, 예산 및 HTTP 호출 상한 적용, latency/progress/retry 계측.
- `reporting.py`: 콘솔 및 JSON 집계, 분자·분모와 null/N/A 처리.
- `fixtures/dataset.json`: Dataset 1.0.0 및 공유 문서와 기대 판정 참조.
- `fixtures/atomic/atomic_cases.json`: 원본 E01~E20의 실행용 변환.
- `reports/`: 생성 JSON은 Git에서 제외합니다. 과거 보고서는 보존하며 `.gitkeep`만 추적합니다.

Dataset은 23개 사례와 56개 기대 요구사항으로 구성됩니다.

- 전체 JD 3개: 각각 11개, 11개, 14개 요구사항.
- Atomic 사례 20개.
- 영문 및 한글 full-stack JD는 동일한 기대 판정을 공유합니다.

기존 CV, JD, expected, atomic fixture 원본은 변경하지 않습니다. 기대 판정이나 anchor를 변경할 때는 dataset version을 올려야 합니다.

### 2. 매칭 엔진과 결과의 의미

동일한 Evidence Unit을 한 번 전달하고 extraction과 comparison이 포함된 단일 응답을 받습니다.

Python은 다음 항목을 검증합니다.

- Evidence ID의 존재, 출처, 중복 및 개수.
- 정확한 원문 범위.
- 추출된 요구사항별 assessment coverage.

공개 `schema_version: "1"`과 `start/end/quote` 계약은 유지하며 `prompt_version: "3"`을 기록합니다.

이전 prompt version 1과 2도 조회 및 평가할 수 있습니다. 과거 보고서의 실험 ID는 기존 의미를 유지합니다.

Prompt는 CV의 관련성이나 충족 여부와 독립적으로 모든 JD 요구사항을 추출하도록 지시합니다.

다음 조건을 보존합니다.

- 필수, 우대, 미지정 중요도.
- AND/OR 조건.
- 요구 수준과 경력 기간.
- 요구사항의 원래 언어.

UNVERIFIED는 지원자의 역량 부족을 의미하지 않습니다.

관련 경험이 있다면 근거로 선택할 수 있지만, 이를 이유로 MATCHED로 승격하지 않습니다. 무관한 근거를 강제로 선택하지 않습니다.

서로 다른 회사, 프로젝트, 기간의 경험을 혼합하여 근거 없는 주장을 생성해서는 안 됩니다. 실제로 존재하지 않는 경험을 생성해서도 안 됩니다.

원문 범위의 정확성은 의미적 정확성을 보장하지 않습니다.

### 3. 평가 방식과 분모

MATCHED를 positive class로 처리합니다.

TP, TN, FP, FN, Accuracy, Precision, Recall, F1은 다음 조건을 만족하는 요구사항만 대상으로 계산합니다.

- 완료된 사례에 속함.
- 유일하게 연결됨.
- 유효한 근거를 포함함.

Provider 실패와 연결 실패는 False Negative로 계산하지 않습니다.

#### 요구사항 연결

생성 ID나 생성 문장의 정확한 일치 대신, 기대 JD quote의 원문 범위와 실제 JD evidence를 연결합니다.

자동 연결은 일대일 관계이며 기대 anchor 전체를 포함해야 합니다.

병합, 분할, 부분 일치, 복수 후보는 manual review 대상으로 처리합니다.

누락은 연결 후보가 없는 기대 항목을 의미합니다.

`unaligned_additions`는 자동으로 환각으로 분류하지 않습니다. 전체 JD의 responsibilities가 기대 qualifications에 모두 열거되어 있지 않으므로 범위 검토가 필요합니다.

중요도는 정답이 명시된 유일 연결만 평가합니다. Atomic 사례에 임의의 중요도를 부여하지 않습니다.

AND/OR 조건, 경력 기간, 수준, 경험의 소속이 의미적으로 보존됐는지는 사람이 검토합니다.

#### Evidence 평가

Suggestion에서 재사용된 근거를 포함하여 모든 evidence 출현의 원문 범위를 정확하게 검사합니다.

Primary evidence coverage, related evidence coverage, weak-only 선택은 명시적인 기대 evidence annotation이 있는 유일 연결만 평가합니다.

해당 사례는 다음과 같습니다.

- E11: Primary 및 weak evidence.
- E19: 기대 근거 없음.
- E20: Related evidence.

E02의 설명형 related evidence annotation은 원문과 정확히 일치하지 않으므로 임의로 수정하지 않습니다.

기대 evidence annotation이 없는 요구사항은 N/A 또는 manual review로 처리합니다.

#### 운영 평가

Operations 지표는 선택된 모든 case repetition을 분모로 사용합니다.

다음 항목을 기록합니다.

- 완료율과 실패 유형.
- Timeout을 포함한 실제 HTTP 시도 횟수.
- 전체 처리 시간.
- 호출별 HTTP latency.
- 제공된 숫자 token usage.

전체 처리 시간에는 엔진 실행 및 DB 예산 처리가 포함되지만 evaluator 채점 시간은 제외됩니다.

HTTP latency는 POST 요청부터 전체 응답 또는 예외 발생까지의 시간입니다. 예산 예약 및 검증 시간은 제외합니다.

분모가 0인 경우 null/N/A로 표시합니다.

Provider 실패, 연결 실패, False Positive/Negative, extraction omission은 각각 구분하여 확인해야 합니다.

### 4. Offline 평가

`backend/`에서 실행합니다.

외부 API 호출 및 DB 연결은 필요하지 않습니다.

```bash
RUN_GEMINI_SMOKE=0 PYTHONPATH=. ../.venv/bin/python -m evaluations.runner

RUN_GEMINI_SMOKE=0 PYTHONPATH=. ../.venv/bin/pytest -q \
  tests/test_evaluation.py tests/test_single_match.py tests/test_evidence_units.py
```

CLI 기본 실행은 fixture validation만 수행합니다. 외부 호출 0회, 품질 지표 N/A인 보고서를 생성합니다.

Mock 테스트는 검증 및 계측 계약을 확인합니다. 실제 모델의 의미 판단 정확성을 보장하지 않습니다.

### 5. Live 평가

Live 평가는 사용자의 명시적 승인이 필요합니다.

기존 서버 설정을 사용합니다.

- `GEMINI_API_KEY`
- `GEMINI_MODEL`
- 전용 `EVALUATION_DATABASE_URL`

평가 DB는 다음 조건을 만족해야 합니다.

- DB 이름이 `wayfaro_eval_`로 시작함.
- Driver가 `postgresql+psycopg`임.
- 실제 DB 이름, `call_limits` migration revision, 예산 테이블이 기대 설정과 일치함.

개발 DB와 동일한 이름 및 URL query override는 거부합니다.

Runner는 DB 생성, migration, reset을 수행하지 않습니다. 평가 DB에 비콘텐츠 예산 레코드만 기록합니다.

전체 Dataset을 재시도 없이 최대 23회 호출로 평가하려면 다음 명령을 실행합니다.

```bash
RUN_GEMINI_EVALUATION=1 PYTHONPATH=. ../.venv/bin/python - <<'PY'
import os
import sys
from dotenv import load_dotenv

load_dotenv('../.env', override=False)
os.execv(sys.executable, [
    sys.executable, '-m', 'evaluations.runner', '--live',
    '--repeats', '1', '--max-cases', '23',
    '--max-attempts', '1', '--max-http-calls', '23',
])
PY
```

`--live`와 `RUN_GEMINI_EVALUATION=1`이 모두 필요합니다.

기존 `--pipeline single` 옵션은 제거됐습니다.

`--case-id` 및 `--category` 반복 지정과 교집합 필터는 유지합니다.

기본 실행 상한:

| 옵션 | 기본값 |
|---|---:|
| `--max-cases` | 3 |
| `--repeats` | 1 |
| `--max-attempts` | 1 |
| `--max-http-calls` | 6 |

설정된 상한을 초과하는 선택은 조용히 잘라내지 않고 거부합니다.

예상 최대 HTTP 호출 수는 다음 두 값 중 작은 값입니다.

- 사례 × 반복 횟수 × 시도 횟수.
- 설정된 HTTP 호출 상한.

해당 값을 실행 전에 표시합니다.

Runner는 사례 시작 및 종료, 안전한 실패 코드, 호출별 HTTP status 및 latency를 출력합니다.

#### 예산 적용 및 재시도

기존 `PostgresCallBudget`은 실제 외부 시도마다 호출 전에 예산을 예약합니다.

실패 및 timeout에 사용된 예산은 환급하지 않습니다. 예산 초과는 재시도하지 않습니다.

재시도를 명시적으로 활성화하면 retryable 오류에 대해 운영 Worker와 동일한 backoff 및 Retry-After 처리를 사용합니다.

기본 평가 설정은 사례당 1회 시도입니다.

정상 실행 시 pipeline attempt당 HTTP 호출은 1회입니다.

분당 호출 한도가 20회라면 빠르게 실행되는 23개 사례 중 일부는 예산에 의해 차단될 수 있습니다.

Runner는 예산을 초기화하거나 자동으로 높이지 않습니다.

평가 DB 예산은 운영 DB 또는 제공자 계정 전체 예산과 합산되지 않습니다.

### 6. 보고서와 한계

JSON 보고서에는 다음 항목이 포함됩니다.

- Dataset, model, prompt, schema version.
- 실행 설정.
- 기대 및 실제 결과.
- 평가 지표.
- 오류 및 manual review 항목.

`cases[].operations.http_requests`에는 호출별 계측 및 제공된 token usage가 포함됩니다.

다음 정보는 보고서에 기록하지 않습니다.

- CV 전문.
- Evidence quote.
- 자유 형식 rationale.
- Raw provider response.
- API key.
- DB URL.

합성 데이터의 수동 검토를 위해 정규화된 생성 요구사항 text와 기대 JD anchor는 포함합니다.

Live 평가 중 라이브러리 로그를 억제하고 종료 후 복구합니다. 예외 본문은 출력하지 않습니다.

#### 종료 코드

| 코드 | 의미 |
|---|---|
| `0` | Fixture validation 또는 선택된 모든 실행 완료 |
| `1` | 하나 이상의 사례 실행 실패 |
| `2` | 설정 또는 준비 오류 |

종료 코드 `0`은 품질 기준 충족을 의미하지 않습니다. False Positive, False Negative, manual review 항목이 존재할 수 있습니다.

한국어 JD 우대사항 누락, 관련 경험 미선택, 근거의 의미적 적합성, 서로 다른 경험의 혼합 위험은 현재 prompt를 기준으로 실제 평가해야 합니다.

과거 평가 보고서의 성능은 prompt version 3에 자동으로 승계되지 않습니다.

### 7. Prompt v3 기준 버전 (2026-11-27)

현재 기준 버전은 다음과 같습니다.

| 구성 요소 | 버전 |
|---|---|
| Engine | 공통 단일 호출 `run_match()` |
| Prompt | 3 |
| Schema | 1 |
| Model | `gemini-3.1-flash-lite` |
| Dataset | 1.0.0 |

아래 결과는 저장된 두 보고서를 직접 비교한 관측 결과입니다. 추가 외부 호출은 수행하지 않았습니다.

두 실행 모두 23개 사례, 반복 1회, 시도 1회, HTTP 상한 23회로 실행됐으며 재시도는 없었습니다.

- 실행 1: `reports/20261127T163540604717Z.json`
- 실행 2: `reports/20261127T165044439096Z.json`

| 지표 | 실행 1 | 실행 2 |
|---|---|---|
| 완료율 | 21/23 (91.30%) | 20/23 (86.96%) |
| TP / TN / FP / FN | 23 / 30 / 0 / 1 | 23 / 30 / 0 / 0 |
| Accuracy | 53/54 (98.15%) | 53/53 (100%) |
| Precision | 23/23 (100%) | 23/23 (100%) |
| Recall | 23/24 (95.83%) | 23/23 (100%) |
| JD anchor 연결 coverage | 54/54 (100%) | 53/53 (100%) |
| Evidence 원문 범위 일치 | 178/178 | 187/187 |
| E11 primary / weak-only | 1/1 / 0/1 | 1/1 / 0/1 |
| E20 related evidence 선택 | 0/1 | 0/1 |
| HTTP 503 / ReadTimeout | 1 / 1 | 3 / 0 |
| HTTP 호출 수 | 23 | 23 |
| 사례 처리 시간 합계 | 278.18초 | 90.61초 |
| HTTP latency 중앙값 | 2.29초 | 2.42초 |
| HTTP latency 범위, 실패 포함 | 0.97~120.01초 | 0.56~19.16초 |

#### 지