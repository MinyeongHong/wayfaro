# Wayfaro Matching Evaluation

[English](#english) | [한국어](#한국어)

---

## English

A synthetic-data-only evaluation tool that executes the same `app.services.matching.pipeline.run_match()` used in production.

Prompt version 4 extracts qualifications and duties separately and assesses only qualifications in a single Gemini call. There are no separate evaluation prompts, replay mechanisms, A/B engines, or `--pipeline` selection options.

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
- `baselines/`: Reviewed public baseline artifacts; see [publication notes](baselines/README.md).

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

New results use schema 2 / prompt 4 with responsibilities and without suggestions or rationale. Exact source offsets remain in the API; the UI hides them. Legacy schema 1 / prompt 1–3 is read unchanged.

Previous prompt versions 1, 2 and 3 remain supported for retrieval and evaluation. Historical experiment identifiers retain their original meaning.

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

Evidence ranges are checked exactly for every occurrence, including legacy suggestions when evaluating schema 1; duties have separate range metrics.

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
LLM_PROVIDER=gemini RUN_GEMINI_EVALUATION=1 PYTHONPATH=. ../.venv/bin/python - <<'PY'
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

This example explicitly selects Gemini. Both `--live` and `RUN_GEMINI_EVALUATION=1` are required.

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

Performance from previous reports does not establish semantic accuracy for prompt version 4.

<a id="prompt-v3-baseline"></a>

### 7. Prompt v3 Baseline — 2026-11-27

The preserved historical v3 baseline uses:

| Component | Version |
|---|---|
| Engine | Shared single-call `run_match()` |
| Prompt | 3 |
| Schema | 1 |
| Model | `gemini-3.1-flash-lite` |
| Dataset | 1.0.0 |

The following results were obtained by directly comparing two stored reports without making additional external calls.

Both executions used 23 cases, one repetition, one attempt, and an HTTP cap of 23. Neither execution used retries.

- Run 1: [Public baseline JSON](baselines/prompt_v3_run_1.json)
- Run 2: [Public baseline JSON](baselines/prompt_v3_run_2.json)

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
- [ ] Verify completed responses contain `prompt_version: "4"` and `schema_version: "2"`, and render correctly.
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

Prompt version 4는 한 번의 Gemini 호출로 요건과 업무를 따로 추출하고 요건만 CV와 비교합니다. 별도의 평가용 prompt, replay, A/B 엔진, `--pipeline` 선택 옵션은 없습니다.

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
- `baselines/`: 검토한 공개 baseline artifact입니다. [공개 검토 기록](baselines/README.md)을 참고하세요.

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

신규 결과는 schema 2 / prompt 4이며 업무를 추가하고 제안·rationale을 제거했습니다. 정확한 offset은 API에 유지하고 화면에서 숨깁니다. Legacy schema 1 / prompt 1–3은 그대로 읽습니다.

이전 prompt version 1, 2, 3도 조회 및 평가할 수 있습니다. 과거 보고서의 실험 ID는 기존 의미를 유지합니다.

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

요건 근거와 legacy schema 1 제안의 원문 범위를 검사합니다. 업무의 원문 범위는 별도 지표로 집계합니다.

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
LLM_PROVIDER=gemini RUN_GEMINI_EVALUATION=1 PYTHONPATH=. ../.venv/bin/python - <<'PY'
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

이 예시는 Gemini를 명시적으로 선택합니다. `--live`와 `RUN_GEMINI_EVALUATION=1`이 모두 필요합니다.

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

과거 평가 결과는 prompt version 4의 의미 판단 개선을 보장하지 않습니다.

<a id="prompt-v3-baseline-ko"></a>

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

- 실행 1: [공개 baseline JSON](baselines/prompt_v3_run_1.json)
- 실행 2: [공개 baseline JSON](baselines/prompt_v3_run_2.json)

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

## Prompt v4 regression evaluation / v4 회귀 평가

`--dataset baseline` (default) retains the original Dataset 1.0.0: 23 cases / 56 requirements.
`--dataset focused` uses [new synthetic v4 fixtures](fixtures/prompt_v4/README.md): 10 cases,
16 requirements and 12 responsibilities. `--dataset full` combines both: 33 cases / 72 expected
requirements; only the 10 focused cases have duty annotations. No original fixture or v3
baseline report has been changed. Browser CV/JD content was not assumed available.

New outputs contain schema 2 / prompt 4. Responsibilities have no classification, importance
or CV evidence. `metrics.responsibilities` reports source-range validity, unique JD-anchor
coverage, missing/ambiguous duties and empty cases independently of requirement classification.
Unannotated duties in the baseline are not assumed absent. Qualification FP/FN and alignment
rules are unchanged. Partial matching of comma lists can still pass source validation: only
live semantic evaluation/manual review can establish whether v4 interprets the list correctly.

Offline validation (no DB or generation):

```bash
RUN_GEMINI_SMOKE=0 PYTHONPATH=. ../.venv/bin/python -m evaluations.runner \
  --dataset focused --max-cases 10 --max-http-calls 10
RUN_GEMINI_SMOKE=0 PYTHONPATH=. ../.venv/bin/python -m evaluations.runner \
  --dataset full --max-cases 33 --max-http-calls 33
RUN_GEMINI_SMOKE=0 PYTHONPATH=. ../.venv/bin/pytest -q tests/test_prompt_v4.py tests/test_evaluation.py
```

Live is NOT automatic. After explicit approval, keep the same model and isolated migrated
`EVALUATION_DATABASE_URL`, then run from `backend/`:

```bash
# Focused: at most 10 HTTP calls, no retries.
LLM_PROVIDER=gemini RUN_GEMINI_EVALUATION=1 PYTHONPATH=. ../.venv/bin/python - <<'PY'
import os
import sys
from dotenv import load_dotenv
load_dotenv('../.env', override=False)
os.execv(sys.executable, [sys.executable, '-m', 'evaluations.runner', '--live',
    '--dataset', 'focused', '--repeats', '1', '--max-attempts', '1',
    '--max-cases', '10', '--max-http-calls', '10'])
PY
```

For full evaluation, replace `focused` with `full` and both `10` limits with `33`.
Existing per-minute/day/output-token budgets still apply; do not reset them to force completion.
The schema change and larger response may affect output tokens, latency and truncation.
No claim of improved semantic accuracy is made before live evaluation.

기존 baseline 23개와 신규 focused 10개를 보존·구분합니다. 업무 coverage와 evidence integrity는
요구사항 분류의 분모에 넣지 않습니다. 독립 요건으로 분리한 결과가 기존 composite anchor와
모호하게 연결되면 manual review로 남기며 임의의 정답률을 만들지 않습니다. Mock 테스트는
형식·근거·버전 호환성을 검증할 뿐 모델의 실제 자연어 해석 정확성을 증명하지 않습니다.
새 업무/관련성 추출을 검증한 다음에만 성능 개선 여부를 판단해야 합니다.

See [architecture / 분석 구조](../../docs/analysis-engine.md). Future tailoring should use the
complete original JD alongside extracted requirements and duties; tailoring/clarification
are not implemented here.

<a id="prompt-v4-baseline"></a>
## Prompt v4 baseline — 2026-12-03

The current single-call engine is the v4 baseline (`gemini-3.1-flash-lite`, result
schema 2). The reviewed [focused report](baselines/prompt_v4_focused.json) and
[full report](baselines/prompt_v4_full.json) retain the original metrics and failures.
Both runs use one attempt per case, no retries. The [v3 baselines](#prompt-v3-baseline)
and all original reports/fixtures remain unchanged.

| Run / case population | Completion | Classification accuracy | Precision | Recall | Requirement extraction alignment | Requirement exact ranges |
|---|---|---|---|---|---|---|
| v3 run 1, original 23 | 21/23 | 53/54 | 23/23 | 23/24 | 54/54 | 178/178 |
| v3 run 2, original 23 | 20/23 | 53/53 | 23/23 | 23/23 | 53/53 | 187/187 |
| v4 Full, original 23 subset | 22/23 | 54/55 | 24/25 | 24/24 | 55/55 | 109/109 |
| v4 Focused, new 10 | 9/10 | 14/14 | 7/7 | 7/7 | 14/15 | 29/29 |
| v4 Full, new 10 subset | 10/10 | 15/15 | 8/8 | 8/8 | 15/16 | 31/31 |
| v4 Full, all 33 (descriptive only) | 32/33 | 69/70 | 32/33 | 32/32 | 70/71 | 140/140 |

Full confusion counts are TP=32, TN=37, FP=1, FN=0; original subset TP=24,
TN=30, FP=1, FN=0; new subset TP=8, TN=7, FP=0, FN=0. Do not compare the
33-case aggregate accuracy directly with v3's 23-case accuracy as evidence of
improvement. Even the original-case subsets have different provider failures and
therefore different scored populations; these are observations, not a controlled
semantic superiority claim.

**Denominators.** Completion includes every selected case. Classification includes
only completed requirements with unique full source alignment (MATCHED positive).
Extraction alignment includes declared expected requirements in completed runs:
original dataset has 56 declared requirements, focused has 16, combined has 72;
failed cases are excluded. V408's split requirement is ambiguous, not a missing
requirement, and excluded from classification. Missing=0 does not imply full unique
alignment. Exact ranges count evaluated evidence spans, including multiple spans per
requirement, not requirements or semantic correctness. Responsibility coverage uses
only explicitly annotated duties in completed cases, independently of classification.
Zero denominators are N/A, not zero accuracy.

Focused responsibility coverage is 12/12 and exact ranges 13/13; Full coverage is
12/12 and exact ranges 24/24. In Full, 14 ranges come from the new cases and 10
from original cases without duty gold annotations. Those unannotated cases cannot
establish responsibility coverage or precision. Expected-empty duty cases pass 6/7
in Focused and 7/8 in Full. Coverage 12/12 does not measure incorrect additions.

**Observed errors and review limits.**

- `ai_fullstack_ko / A09`: Full produces a false positive for technical emotion
  recognition; v3 classified this requirement UNVERIFIED. Exact source evidence
  does not establish technical equivalence.
- `V408`: both v4 runs split one annotated requirement into two, causing alignment
  ambiguity, and repeat the same qualification as a responsibility. Automatic
  accuracy excludes this item; manual review is required.
- `V410`: Full additionally labels an organization-introduction sentence as a duty.
  Focused does not exhibit that addition. Correct 12/12 coverage hides this error.
- `E20`: Full, like both v3 baselines, selects none of the annotated related evidence
  (0/1) despite the correct UNVERIFIED classification. Evidence gold annotations are
  sparse (Full primary 1/1, related 0/1); they cannot establish broad relevance quality.
- User-reported private Salesforce browser case: Flow-only evidence was used to
  mark a combined Flow/Reports/Dashboards requirement MATCHED. This is a separate
  qualitative observation, not a dataset score or independently replayed report.
  No private CV/JD text is stored or published here. V401's synthetic success does
  not prove resolution of the private case.
- Deterministic evidence integrity checks exact original ranges. They do not prove
  semantic relevance, completeness, employment provenance or full requirement fulfilment.
  The small synthetic dataset and limited gold annotations do not represent real-world
  multilingual CV/JD distributions.

**Operations.** Focused uses 10 HTTP calls, completes 9 cases, and times out on V407;
completed-case latency is 0.95–5.59s. Full uses 33 calls, completes 32 cases, and times
out on E01; completed-case latency is 0.99–77.54s. Totals including failures are
138.94s / 347.49s. No HTTP 503 occurs in these v4 runs. Historical v3 runs include
HTTP 503 and a read timeout, with completed latency 1.08–78.70s and 1.10–19.19s.
Provider variability is observed; these reports do not identify its cause or isolate
network, load, model execution or prompt effects. Timings are not service guarantees.

**Future tailoring boundary.** MATCHED is an analysis judgment, not factual permission
to add an experience, skill, role, outcome or number to a CV. Future tailoring must
use original CV/user-confirmed experience with explicit provenance and user review,
as well as the complete original JD. Tailoring and clarification remain unimplemented.

<a id="prompt-v4-baseline-ko"></a>
## Prompt v4 baseline — 한국어

현재 단일 호출 엔진을 v4 baseline으로 기록합니다. 모델은 `gemini-3.1-flash-lite`,
결과 schema는 2입니다. [Focused 공개 보고서](baselines/prompt_v4_focused.json)와
[Full 공개 보고서](baselines/prompt_v4_full.json)는 기존 수치와 실패를 그대로 보존합니다.
위 표는 기존 23개와 신규 10개를 분리한 실제 집계이며, 모든 실행은 사례당 1회·재시도 0입니다.

- v3 실행 1: 완료 21/23, 정확도 53/54, Precision 23/23, Recall 23/24, 추출 alignment
  54/54, 요건 evidence integrity 178/178. 실행 2: 완료 20/23, 정확도 53/53,
  Precision 23/23, Recall 23/23, alignment 53/53, integrity 187/187.
- v4 Full 기존 23개: 완료 22/23, 정확도 54/55, Precision 24/25, Recall 24/24,
  alignment 55/55, 요건 integrity 109/109. TP24/TN30/FP1/FN0입니다.
- 신규 10개: Focused 완료 9/10·정확도 14/14·Precision 7/7·Recall 7/7·alignment
  14/15·요건 integrity 29/29. Full에서는 완료 10/10·정확도 15/15·Precision 8/8·
  Recall 8/8·alignment 15/16·요건 integrity 31/31입니다.
- Full 전체: 완료 32/33, 정확도 69/70, Precision 32/33, Recall 32/32,
  TP32/TN37/FP1/FN0, 추출 alignment 70/71, 요건 integrity 140/140입니다.
  데이터셋이 다른 aggregate accuracy를 직접적인 개선 근거로 사용하지 않습니다.
  기존 사례만 비교해도 공급자 실패에 따른 평가 대상 차이가 남습니다.

**평가 범위와 분모:** 완료율은 선택한 모든 사례입니다. 판정 지표는 완료되고 원문
근거로 유일하게 연결된 요건만 포함하며 MATCHED가 positive입니다. 추출 alignment는
완료 사례의 기대 요건이 분모입니다(전체 기대량은 기존 56개·신규 16개·총 72개).
실패 사례와 V408의 모호한 연결은 판정 분모에서 제외됩니다. 누락 0도 완전한 유일
연결을 의미하지 않습니다. Evidence integrity는 요건 수가 아닌 검증한 span 수이며
의미적 관련성이나 전체 요건 충족을 보장하지 않습니다. 분모 0은 N/A입니다.

업무 coverage는 명시적으로 주석된 기대 업무만 별도 평가합니다. Focused 12/12·
업무 integrity 13/13, Full 12/12·24/24입니다. Full의 span 중 14개는 신규 사례,
10개는 업무 gold가 없는 기존 사례입니다. 기존 사례의 업무 coverage/precision은
확정할 수 없습니다. 업무가 없어야 하는 사례는 Focused 6/7, Full 7/8 통과이므로
coverage 12/12만으로 불필요한 업무 추가가 없다고 판단할 수 없습니다.

**알려진 한계:**

- `ai_fullstack_ko A09`: 기술적 감정 인식 관련 FP가 Full에 발생했습니다. v3에서는
  UNVERIFIED였습니다. 정확 인용이 기술적 동등성의 증명은 아닙니다.
- 실제 Salesforce 브라우저 사례: Flow 근거만으로 Reports/Dashboards까지 포함한
  요건을 MATCHED 처리한 사용자 관찰입니다. 평가 점수에 포함하거나 재현을 주장하지
  않습니다. 실제 CV/JD 원문은 보관·공개하지 않습니다. 합성 V401 성공이 해결을 증명하지 않습니다.
- V408: 두 실행 모두 요건 분할로 alignment ambiguity가 발생하고 같은 내용을 업무로도
  추출했습니다. 정확도 분모에서 빠지므로 별도 수동 검토가 필요합니다.
- V410: Full에서 조직 소개 문장을 업무로 오분류했습니다. Focused에는 해당 추가가 없습니다.
- E20: 두 v3와 v4 Full 모두 관련 근거 0/1 선택입니다. 올바른 UNVERIFIED와 관련 근거
  선택 품질은 별개입니다. Full primary gold 1/1·related gold 0/1 등 주석 범위가 좁고,
  작은 합성 데이터셋만으로 실제 다국어 문서의 일반화 성능을 확정할 수 없습니다.

Focused는 10회 호출 중 V407 read timeout, Full은 33회 중 E01 read timeout입니다.
완료 사례 시간은 각각 0.95–5.59초 / 0.99–77.54초이며 실패를 포함한 합계는
138.94초 / 347.49초입니다. 이번 v4 두 실행에는 503이 없지만 v3에는 503과 timeout이
있었습니다. 변동성은 관찰되지만 원인을 네트워크·모델·부하·프롬프트로 단정하지 않습니다.

향후 Tailoring에서 MATCHED 자체를 새 경력·기술·성과·수치를 추가하는 사실 근거로
사용하면 안 됩니다. 원본 CV와 사용자 확인 경험의 소속·근거, 전체 원본 JD 및 사용자
검토가 필요합니다. Clarification/Tailoring은 아직 구현하지 않습니다.

## Current engine version / 현재 실행 버전

The production/evaluation engine now generates Prompt v7 results with the unchanged
schema 2 structure. Schema 1 / prompt 1–3 and schema 2 / prompt 4–6 remain readable.
The supplied v7 prompt is based on v5 with extraction-policy changes only. Evaluation
metadata already uses the engine's active `PROMPT_VERSION`; pacing and budgets remain
unchanged. Existing fixtures, expected labels, baselines and reports are preserved.
The [v6 expectation-policy review](PROMPT_V6_REVIEW.md) is historical, not v7 gold.
Private v7 live evaluations have been conducted. Their data and reports remain private;
no validated public v7 baseline or improvement in semantic accuracy has been established.

현재 엔진은 schema 2 구조를 유지한 Prompt v7이며 기존 v1~v6 조회를 보존합니다.
제공된 v7는 v5의 추출 정책만 변경했습니다. 두 평가 실행기는 실제 공통 실행 버전을
기록합니다. 기존 fixture·기대값·baseline·보고서와 pacing·예산은 그대로 유지합니다.
[v6 기대값 검토](PROMPT_V6_REVIEW.md)는 과거 기록입니다. Private v7 Live 평가는 수행했으며
해당 데이터와 보고서는 비공개로 유지합니다. 검증된 공개 v7 baseline이나 의미적 정확성 개선은
아직 확립되지 않았습니다.


## Provider selection / 공급자 선택

Claude Haiku 5.5 is the active default (`LLM_PROVIDER=claude`). Configure it with
`LLM_PROVIDER=claude`, `CLAUDE_MODEL=claude-haiku-5-5` and a server-only
`CLAUDE_API_KEY`. Both evaluation entry points reuse the production adapter,
Prompt v7, `run_match()`, deterministic validation and the shared PostgreSQL
call budget. No fallback or adapter retries are introduced. Claude reports
numeric input/output/cache token usage; Gemini metadata remains unchanged.
Model comparison `--model` overrides only that evaluation adapter; when omitted,
the selected provider's model environment variable is used.

Offline validation performs no HTTP calls:

```bash
cd backend
PYTHONPATH=. ../.venv/bin/python -m evaluations.runner --dataset full
```

An additional explicitly authorized Claude synthetic evaluation can use the existing
isolated, migrated `wayfaro_eval_*` database (never the development database):

```bash
LLM_PROVIDER=claude CLAUDE_MODEL=claude-haiku-5-5 RUN_CLAUDE_EVALUATION=1 \
  PYTHONPATH=. ../.venv/bin/python -m evaluations.runner --live --dataset full \
  --case-id E01 --max-cases 1 --max-attempts 1 --max-http-calls 1
```

Supply `CLAUDE_API_KEY` and `EVALUATION_DATABASE_URL` through the server environment;
do not print them. `RUN_LLM_EVALUATION=1` is an alternative explicit opt-in for the
selected provider. The existing `RUN_GEMINI_EVALUATION=1` authorizes Gemini only,
not Claude. Private comparison still requires `--allow-private-upload`, preserves
13-second pacing and writes only into Git-ignored private reports. Historical
baselines and fixtures are unchanged. Additional live calls still require explicit approval.

기본 공급자는 Claude Haiku 5.5입니다. 위 환경변수로 설정하며, 평가도 운영과
같은 단일 호출 엔진·근거 검증·PostgreSQL 예산을 사용합니다. Gemini 전용 opt-in으로는
Claude 호출을 허용하지 않습니다. Claude 전용 또는 현재 공급자에 대한 공통 opt-in이
별도로 필요합니다. 키·평가 DB URL을 출력하지 않으며 개발 DB를 사용하지 않습니다.
기존 baseline은 그대로 보존하며, mock 검증으로 실제 Claude의 의미 판단 정확성이나
계정별 모델 접근 가능성을 보장하지 않습니다.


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


## 활성 공급자 체크포인트

Claude Haiku 5.5(`claude-haiku-5-5`)를 기본 활성 공급자로 사용합니다. Gemini는
`LLM_PROVIDER=gemini`를 명시하면 계속 사용할 수 있으며 자동 fallback은 없습니다.
Prompt v7, schema v2, architecture A 및 단일 호출 엔진은 유지합니다.
사용자가 Claude smoke test 성공을 확인했습니다. 로컬 private 보고서에서도 v7/schema v2
평가 4건의 완료를 확인했으며, 각 사례는 HTTP 1회·재시도 0회였습니다.
원문·근거·보고서는 Git에서 제외하며 공개하지 않습니다. 이는 해당 입력에서의 실행 확인이며,
의미 정확성 개선이나 검증된 공개 Claude baseline을 뜻하지 않습니다.
이번 정리에서는 추가 Live 호출을 하지 않았습니다. API와 Worker의 공급자를 동일하게
설정해야 하며, 공급자 변경 후에는 해당 공급자에 대한 새 동의가 필요합니다.
