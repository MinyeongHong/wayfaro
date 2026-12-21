# Wayfaro

[English](README.md) | **한국어**

원문 근거를 기반으로 CV와 채용공고를 비공개로 비교하는 서비스입니다.

CV와 Job Description(JD)을 텍스트로 붙여넣고, 현재 외부 AI 전송 정책을 확인한 뒤 명시적으로
동의하면 임시 분석을 시작합니다. 회원가입, 파일 업로드, CV 영구 저장은 제공하지 않습니다.
사용자 화면은 영어이며 React/TypeScript/Vite, FastAPI, SQLAlchemy, PostgreSQL을 사용합니다.

## 범위와 결과의 의미

선택한 LLM 공급자의 단일 호출에서 CV 관련성과 독립적으로 JD의 경력 요구사항을 추출하고, 각 요건을
판정한 뒤 충족 근거 또는 관련 경험의 근거를 선택합니다.

결과는 `MATCHED`와 `UNVERIFIED`로 구분합니다. UNVERIFIED는 CV만으로 충족을 확인할 수
없다는 뜻이며 실제 역량 부족을 의미하지 않습니다. Responsibilities는 JD 근거만 있는 별도
업무 목록으로 추출하며 중요도나 매칭 판정을 붙이지 않습니다. 신규 결과에서 일반적인 개선
제안·확인 질문·rationale은 생성하지 않습니다. CV_GAP/SKILL_GAP을 확정하지 않습니다. 종합 점수는 없고,
취업 자격은 `NOT_ASSESSED`로 유지합니다.

Pydantic으로 결과를 검증합니다. 근거는 원문과 정확하게 일치해야 하며 위치는 Unicode
code point 기준입니다. 잘못된 offset은 정확한 quote가 원문에 유일하게 존재할 때만 복구합니다.
반복 quote는 기존 offset이 정확한 경우에만 허용합니다. 원문에 없거나 변형됐거나 위치가
모호한 quote는 거부합니다. Gemini 전송용 스키마에서만 `maxItems`를 제거하며 로컬 Pydantic
제한은 계속 적용합니다.

## DB 전환 — 실행 전 확인

현재 migration 순서는 `cv_initial` → `call_limits`(head)입니다.
`cv_initial`은 `background_jobs`, `analysis_sessions`, `cv_match_analyses`를 생성하고,
`call_limits`는 요청 빈도와 LLM 호출 예산 기록용 테이블을 추가합니다.

이전 Discovery migration 이력은 교체됐으며 **과거 Discovery DB와 호환되지 않습니다**.
오래된 스키마에 upgrade하거나 stamp로 불일치를 숨기지 마세요. 현재 스키마와 호환되는 개발
DB는 유지하며, 단일 호출 엔진과 prompt version 7 때문에 초기화할 필요는 없습니다.

DB 삭제·재생성은 PostgreSQL 인스턴스, DB 이름, 연결된 클라이언트와 삭제 범위를 확인한 뒤
별도 승인을 받아야 합니다. 다른 DB나 Docker volume을 삭제하지 않습니다. 과거 Discovery
작업 호환 코드는 지원하지 않으며 이전 코드·스키마는 Git 이력에서 확인합니다.

호환되는 빈 DB로 새 환경을 시작할 때:

```sh
docker compose up --build
```

Frontend: http://localhost:5173 · API 문서: http://localhost:8000/docs.
Compose는 기존 개발 DB 식별자를 유지합니다. `down -v`는 실행하지 마세요.
수동 실행 시 프로젝트 로컬 가상환경과 호환되는 DB를 사용합니다.

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
# 아래 명령 전에 DATABASE_URL을 설정합니다. 과거 개발 스키마를 대상으로 실행하지 않습니다.
cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/uvicorn app.main:app --reload
# 다른 터미널에서 동일한 backend 경로와 환경을 사용합니다.
../.venv/bin/python -m app.workers.runner
```

프론트엔드는 Node.js 22를 사용합니다. `frontend/`에서 `npm ci`, `npm run dev`를 실행합니다.

## 환경 설정

`.env.example`을 참고하세요. 백엔드는 환경변수와 실행 디렉터리의 `.env`를 읽습니다.
Compose는 프로젝트 루트 환경 설정을 읽어 서버 설정을 전달합니다. API와 Worker 설정은
일관되게 맞춰야 합니다.

- `DATABASE_URL`: 호환되는 PostgreSQL DB 주소.
- `LLM_PROVIDER`: `claude`(기본값) 또는 `gemini`. API와 Worker를 동일하게 설정합니다.
- `GEMINI_API_KEY`, `GEMINI_MODEL`: Gemini 서버 전용 키와 모델.
- `CLAUDE_API_KEY`, `CLAUDE_MODEL`: Claude 서버 전용 키와 모델. 모델 ID는 `claude-haiku-5-5`입니다.
  키를 `VITE_*`에 넣지 않습니다. 설정이 없으면 실패하며 다른 공급자로 자동 전환하지 않습니다.
  Claude는 thinking을 명시적으로 비활성화하고 native structured JSON을 사용합니다.
  지원하지 않는 제약은 전송용 스키마에서만 제외하며 로컬 Pydantic·근거 제한은 유지합니다.
- `CV_MATCH_RETENTION_HOURS`: 임시 문서·결과 보관 시간. 기본 24시간, 범위 1–168시간.
- `CV_MATCH_COOKIE_SECURE`: 기본 true. 로컬 HTTP 테스트에서만 false를 사용합니다.
- `CV_MATCH_ALLOWED_ORIGINS`: 신뢰할 프론트엔드 Origin의 정확한 문자열을 담은 JSON 배열.
- `CV_MATCH_SESSION_LIMIT`: 익명 세션의 활성 분석 한도. 기본 10개.
- `CV_MATCH_GLOBAL_PENDING_LIMIT`: pending/processing 처리 용량. 기본 100개.
- `CV_MATCH_GLOBAL_DAILY_LIMIT`: 최근 하루의 제출 한도. 기본 200개.
- `VITE_API_URL`: 프론트엔드 API 기본 URL. secret을 포함하지 않습니다.

## API와 소유권

| Endpoint | 계약 |
| --- | --- |
| `GET /api/v1/health` | 상태 확인 |
| `GET /api/v1/analyses/policy` | 현재 동의 정책, 공급자 정책, 제한 |
| `POST /api/v1/analyses` | `{cv_text, jd_text, consent: true, policy_version}`; HTTP 202 |
| `GET /api/v1/analyses/{analysis_id}` | 소유한 분석의 상태, 만료, 결과 또는 안전한 오류 |
| `DELETE /api/v1/analyses/{analysis_id}` | 소유권과 CSRF를 확인한 삭제; HTTP 204 |
| `GET /api/v1/tasks/{task_id}` | 소유한 분석 작업의 상태와 시도 정보 |

POST 응답은 `analysis_id`, `task_id`, `status`, `status_url`, `expires_at`, `csrf_token`을
포함합니다. 정책 API가 반환한 현재 버전을 사용하며 과거 버전을 가정하지 않습니다.
첫 POST는 익명 HttpOnly 세션 쿠키와 별도의 CSRF 쿠키를 발급합니다. 기존 세션의 POST와
DELETE에는 `X-CSRF-Token`이 필요하고 GET에는 필요하지 않습니다. 요청에 쿠키를 포함해야 하며,
변경 요청에는 Origin 검사를 적용합니다. 없거나 만료됐거나 다른 사용자 소유인 분석은 노출하지
않습니다. 전체 스키마는 `/docs`에서 확인합니다.

브라우저의 문서·결과·분석 식별자는 메모리에만 유지합니다. 페이지 URL, 브라우저 저장소,
로그나 analytics에 넣지 않습니다. 접수 여부가 불명확한 POST는 자동 재전송하지 않습니다.
사용자는 GET polling을 재개하거나 명시적으로 새 요청을 시작할 수 있습니다.

## 개인정보 보호와 Worker 동작

선택한 Gemini 또는 Claude API에 문서를 전송하기 전에 해당 공급자에 대한 동의가 필요합니다.
정책 API가 현재 공급자를 안내합니다. 공급자 변경 후에는 새 동의가 필요하며, 이전 공급자
정책으로 대기 중인 작업은 전송 전에 `CONSENT_RENEWAL_REQUIRED`로 실패합니다.
공급자 변경과 무관하게 기존 결과 조회·삭제는 가능합니다. Wayfaro에서 삭제해도 이미
공급자에게 전송된 내용을 회수할 수는 없습니다. 정책 API가 제공하는 공급자 정책 URL을
확인하세요. 일반 테스트에는 실제 공급자 호출이 필요하지 않습니다.

임시 원문과 결과는 삭제·만료 전까지 PostgreSQL에 저장합니다. 만료 즉시 조회를 차단하고,
실행 중인 Worker가 주기적으로 개인정보를 삭제합니다. 정리는 일반적으로 60초마다 확인합니다.
익명 세션은 최대 7일 유지합니다. 민감정보를 제거한 작업 기록은 상태·예산 관리를 위해 남을 수
있습니다. DB 백업과 외부 공급자의 보관 정책은 별도로 관리해야 합니다.

PostgreSQL Worker는 `cv_compare`를 처리하며 `SKIP LOCKED`로 작업을 분배합니다.
300초 lease를 30초마다 연장합니다. 결과 저장과 완료 처리 전에 작업 토큰과 DB 시각 기준
만료 여부를 검사합니다. 실패는 최대 시도 횟수 내에서 재시도하며 지수 backoff는 5초부터
최대 1시간까지 적용합니다. `Retry-After`는 최대 24시간까지 대기를 늘릴 수 있습니다.
지원하지 않는 작업 유형은 최종 실패합니다. Redis, Celery, 과거 작업 handler는 없습니다.

LLM 진단에는 안전한 코드, 숫자 HTTP 상태와 확인 가능한 `extraction`/`comparison` 검증
단계만 포함합니다. 단일 외부 호출 실패를 특정 하위 단계의 실패로 잘못 표시하지 않습니다.
ReadTimeout은 HTTP 오류와 구분합니다. 공급자 원본 응답, 인증 헤더, 문서와 키는 진단에
포함하지 않습니다. HTTP 400만으로 특정 스키마 호환성 문제를 단정하지 않습니다.

## 검증

저장소 루트에서 **독립된 임시 PostgreSQL 16 인스턴스**를 사용합니다. 개발 DB는 테스트
대상으로 사용하지 않습니다. 다음 예시는 개발 volume을 연결하지 않는 컨테이너를 만듭니다.

```sh
wayfaro_test_container=$(docker run --rm -d \
  --tmpfs /var/lib/postgresql/data:rw \
  -e POSTGRES_USER=wayfaro_test -e POSTGRES_PASSWORD=local-test-only \
  -e POSTGRES_DB=wayfaro_test -p 127.0.0.1:55432:5432 postgres:16-alpine)
docker exec "$wayfaro_test_container" pg_isready -U wayfaro_test -d wayfaro_test
# DB가 준비된 뒤 테스트를 실행합니다.
TEST_DATABASE_URL=postgresql+psycopg://wayfaro_test:local-test-only@127.0.0.1:55432/wayfaro_test \
  RUN_GEMINI_SMOKE=0 PYTHONPATH=backend .venv/bin/python -m pytest -q -rs backend/tests
.venv/bin/ruff check backend/app backend/tests backend/evaluations --select E4,E7,E9,F
docker stop "$wayfaro_test_container"
```

각 PostgreSQL 테스트는 고유한 schema를 만들고 해당 schema만 정리합니다. Migration 테스트는
실제 Alembic 실행 환경에서 head/version metadata, 반복 upgrade, downgrade, 재적용을
확인합니다. Offline 테스트는 생성된 DDL과 index를 비교합니다. `TEST_DATABASE_URL`이 없으면
PostgreSQL 테스트가 skip되므로 통과했다고 보고할 수 없습니다.

```sh
cd frontend
npm ci
npm test
npm run typecheck
npm run build
```

`test_match_live.py`는 합성 데이터만 사용하는 별도 opt-in Gemini smoke test입니다.
`RUN_GEMINI_SMOKE=1`과 공급자 설정을 명시해야 실행되며 승인 없이 활성화하지 않습니다.
기본 테스트는 mock LLM과 mock HTTP transport를 사용합니다.

## 코드 읽기 순서

백엔드 경로는 `backend/app/` 기준입니다. `models/core.py`, `api/analysis.py`,
`services/matching/schemas.py`, matching의 `storage.py`, `workers/runner.py`, matching의
`worker.py`, `pipeline.py`, `llm.py`, `privacy.py` 순서로 읽습니다.

프론트엔드는 `frontend/src/App.tsx`부터 시작해 `features/analysis/`의
`pages/AnalysisPage.tsx`, `hooks/useAnalysis.ts`, `controllers/analysisController.ts`,
`state/analysisState.ts`, `repositories/analysisRepository.ts`, `models/analysisTypes.ts`,
`utils/analysisText.ts`, `components/AnalysisResults.tsx` 순서로 읽습니다.
자세한 설명은 [프론트엔드 학습 안내](frontend/README.md)를 참고하세요.

## 기록된 검증 결과 — 2026-11-27

- 사용자 로컬에서 독립 PostgreSQL 통합 테스트를 포함한 백엔드 실행: **256 passed, 1 skipped**.
- 에이전트 환경의 백엔드: **215 passed, 42 skipped**. 독립 `TEST_DATABASE_URL`이 필요한
  PostgreSQL 테스트 41개와 실제 Gemini 테스트 1개가 skip됐습니다.
- 프론트엔드: **57 passed**. TypeScript, Vite 프로덕션 빌드, Ruff, `git diff --check` 통과.
- FastAPI/Starlette TestClient와 Alembic 설정의 기존 deprecation warning이 있습니다.
  이는 당시 기록이며 이번 번역 작업에서 테스트를 다시 실행한 결과가 아닙니다.

### 단일 호출 Evidence ID 분석 — prompt version 7

Python이 요청 안에서 사용하는 `cv_…`, `jd_…` Evidence Unit을 생성합니다. 선택한 공급자는 요건을
추출하고 ID를 선택하며 원문 quote나 character offset을 생성하지 않습니다. Python은 ID를
정확한 원문 범위로 변환하고 기존 근거 검증을 통과한 결과만 제공합니다.

신규 결과는 `schema_version: "2"` / `prompt_version: "7"`이며 기존 업무·근거 구조와
제안·rationale을 생성하지 않는 계약을 유지합니다. schema 2 / prompt 4·5·6도 계속 조회할 수 있습니다. `start/end/quote`는 내부 검증과 API에 유지하고 UI에서 offset은
숨깁니다. 기존 schema 1 / prompt version 1·2·3은 계속 조회할 수 있습니다. Production과 Evaluation은
replay나 별도 평가 prompt 없이 같은 `run_match()` 엔진을 사용합니다. UNVERIFIED에도 관련
CV 근거를 포함할 수 있지만 요건 충족을 확정하지 않습니다. 무관한 근거를 강제하지 않으며
UNVERIFIED의 빈 근거도 유효합니다.

원문 줄을 기준으로 단위를 만들며 빈 줄과 명시적 bullet은 구조적 블록을 시작합니다.
이어지는 줄은 블록 관계를 유지합니다. 1,200 Python code point를 넘는 줄은 공백 경계나 길이
기준으로 분할합니다. Unicode normalization, 공백 압축, 줄바꿈 변경을 하지 않으며 비공백
내용이 빠지지 않았는지 검사합니다. 반복 문장도 위치별로 별도 ID를 갖습니다. `block_id`는
구조적 문맥이며 검증된 회사·프로젝트·직책 소속이 아닙니다. 불규칙한 PDF 복사 텍스트의 읽기
순서는 여전히 모호할 수 있으며 PDF parser는 제공하지 않습니다.

알 수 없는 ID, 잘못된 출처, 중복 및 초과 참조는 해당 시도를 실패시킵니다. 안전한 진단 코드는
`EVIDENCE_UNKNOWN_ID`, `EVIDENCE_WRONG_SOURCE`, `EVIDENCE_DUPLICATE_ID`,
`EVIDENCE_COUNT_INVALID`, `EVIDENCE_RANGE_MISMATCH`, `EVIDENCE_INPUT_TOO_LARGE`입니다.
직렬화한 공급자 요청 크기 초과는 기존 `LLM_REQUEST_TOO_LARGE`로 처리합니다. 원문, quote,
offset과 모델 응답은 오류에 포함하지 않습니다. 기존 제한된 재시도와 외부 호출 예산을 적용합니다.

정확한 출처가 의미 판단의 정확성을 보장하지는 않습니다. 유효한 ID도 무관한 근거일 수 있고,
요구사항을 잘못 읽거나 서로 다른 경험을 혼합할 수 있습니다. 다국어 mock 테스트는 계약과
원문 처리를 검증하며 실제 Gemini 판단을 보장하지 않습니다. Clarification과 Tailoring은
아직 구현하지 않았습니다. 향후 Tailoring은 추출된 요건·업무뿐 아니라 전체 원본 JD도
사용해야 합니다. [분석 엔진 구조](docs/analysis-engine.md)를 참고하세요.

### Evaluation baseline (Prompt v3/v4)

Prompt v3는 보존된 과거 baseline이며 현재 엔진은 v7입니다. Private v7 Live 평가는 수행했습니다.
해당 데이터와 보고서는 비공개로 유지하며, 검증된 공개 v7 baseline이나 의미적 정확성 개선은
아직 확립되지 않았습니다. v4 Focused/Full Live 결과를 기존·신규 사례로 분리해 보존했으며 의미적 오류도 남아 있습니다.
서로 다른 데이터셋의 aggregate accuracy로 개선을 주장하지 않습니다. Production과 Evaluation이 같은
`run_match()`를 사용합니다. 2026-11-27 v3 및 2026-12-03 v4 Live 실행과 한계는
[Evaluation 기준 기록](backend/evaluations/README.md#prompt-v4-baseline-ko)에 정리돼 있습니다.
이 기준은 의미적 정확성이나 공급자 가용성을 보장한다는 뜻이 아닙니다.

MATCHED 자체는 향후 CV Tailoring에 새 경험을 추가할 사실 근거가 아닙니다. 원본 또는 사용자 확인 경험과 사용자 검토가 필요합니다.

v7는 v5의 추출 정책만 변경하며 구체적인 업무 역량·경험 맥락을 보존하고 주관적 주장을 제외합니다. [v6 기대값 검토](backend/evaluations/PROMPT_V6_REVIEW.md)는 과거 기록이며 v7 gold annotation이 아닙니다. 실제 v7 의미적 개선은 아직 검증하지 않았습니다.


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
