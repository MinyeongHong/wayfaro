# Analysis engine / 분석 엔진

## Prompt v7

```text
POST /analyses -> PostgreSQL queue -> Worker
  -> run_match(cv_text, jd_text, adapter)
     -> build_units(CV/JD)
     -> ONE budgeted Gemini call: MatchingSelection
        extraction: requirements + responsibilities + excluded eligibility IDs
        comparison: requirement assessments (MATCHED / UNVERIFIED + CV IDs)
     -> strict Pydantic validation
     -> resolve_ids + verify_evidence (source-specific exact quotes/code-point offsets)
     -> coverage/duplicate checks, responsibilities ordered by JD position
     -> MatchResult: schema 2 / prompt 7
  -> fenced result persistence -> owned GET -> React tabs
```

The queue, lease, heartbeat, retry, ownership, consent, CSRF, Origin, retention,
deletion, request limits and per-external-attempt budget remain unchanged. One engine
attempt makes at most one external generation request; Worker retries remain bounded.
Production and evaluation both call the same `run_match()`, with no LLM judge or replay.

Requirements are candidate qualifications. They retain importance, classification
and CV evidence. Responsibilities describe future duties, retain JD order and evidence,
and have no importance, assessment or CV evidence. Company introductions, benefits,
hiring steps and work authorization are not duties. Work eligibility is NOT_ASSESSED.

Interpret cumulative, alternative, illustrative and ambiguous lists contextually.
No punctuation parser infers AND/OR. Atomic extraction must preserve shared level,
duration, scope, alternatives and examples. A valid source ID proves provenance,
not semantic sufficiency. False matches can pass deterministic validation and must
be measured by semantic evaluation/manual review.

Schema 2 has no generated rationale, suggestions or confirmation questions. React
shows one limits notice, Requirements/Responsibilities tabs and exact quotations.
Offsets remain in the API and validation but are not rendered. Tabs are local state;
no API request is needed to switch. Legacy schema 1 / prompt 1–3 remains a separate
read-only model, including its original rationale/suggestions. These are validated
but not displayed; missing legacy responsibilities are labelled as not extracted.

No migration: the result remains in the existing JSON column. New clients must
support schema 2 before new results are displayed. API paths and anonymous session
contracts are unchanged. Existing v3 reports and fixtures are preserved.

Future Experience Clarification and CV Tailoring are separate stages, not implemented.
Future tailoring should use the complete original JD as well as extracted requirements
and responsibilities, retaining provenance and user control. This direction adds no
permanent CV storage, new data model or additional generation call now.

## 한국어

단일 호출에서 자격요건과 입사 후 업무를 별도로 추출합니다. 요건에는 기존 중요도·판정·CV 근거를
유지하며 업무에는 JD 근거만 부여합니다. 쉼표·슬래시·괄호만으로 논리 관계를 정하지 않고 문맥,
동사·수식어·기술 범주·수준·공통 경력 기간을 함께 해석하도록 지시합니다. 의미가 불명확하고
충분한 근거가 없으면 UNVERIFIED이며, 대안·예시를 전부 필수 조건으로 바꾸지 않습니다.

Python은 원문 단위 생성, ID·출처·개수·원문 일치와 판정 coverage를 결정론적으로 검증합니다.
이 검증만으로 기술적 동등성이나 의미적 충족을 확정하지 않습니다. 의미 검증을 위한 추가
LLM 호출은 없으며 Offline mock과 Live semantic evaluation을 구분합니다.

신규 결과는 schema 2 / prompt 7이고 제안·확인 질문·rationale을 생성하지 않습니다.
기존 schema 1 / prompt 1–3은 별도 legacy 모델로 그대로 읽으며 원본 JSON을 재작성하지 않습니다.
UI는 legacy 제안·질문을 숨기고 업무가 추출되지 않았던 결과임을 구분합니다. offset은 검증과
API에는 남고 화면에서는 숨깁니다. 탭은 로컬 상태이며 Controller·polling 정책은 바꾸지 않습니다.

결과 저장은 기존 JSON 컬럼을 사용하므로 migration이 없습니다. API 경로, 개인정보 보호,
소유권·CSRF·만료·삭제, Worker/Queue, 재시도, 요청 및 호출 예산은 유지합니다.
향후 Clarification/Tailoring은 별도 단계이며, Tailoring은 추출 결과뿐 아니라 전체 원본 JD도
사용해야 합니다. 이번 작업에 해당 기능이나 영구 CV 저장 모델을 추가하지 않습니다.

## Baseline and future generation boundary / 기준 버전과 생성 경계

Prompt v4 is the recorded baseline; see the [reviewed live results and limitations](../backend/evaluations/README.md#prompt-v4-baseline).
MATCHED is not a factual source for adding experience in future tailoring. Generation
must trace facts to original or user-confirmed experience, preserve company/project/role/date
provenance and require user review. Exact evidence validation does not establish semantic relevance.

v4 baseline의 [실제 평가와 한계](../backend/evaluations/README.md#prompt-v4-baseline-ko)를
보존합니다. MATCHED는 새 경력 추가를 허용하는 사실 근거가 아닙니다. 향후 생성은
원본 또는 사용자 확인 경험에 근거하고 경력 소속과 사용자 검토를 유지해야 합니다.
정확 인용 검증 자체는 의미적 관련성을 증명하지 않습니다.

## Prompt v5 scope / v5 변경 범위

Extraction, Assessment and Evidence Selection are separate responsibilities inside the
same single call. Repeated narrative/must-have requirements consolidate with explicit
importance and compatible qualifiers; preferred extensions must not become required.
Workplace attendance, relocation and travel conditions are outside career matching and
are not mislabeled as legal eligibility. Evidence prioritizes attributable work and
scoped duration. Payment/subscription, LLM integration/training and general LLM/agentic
experience are distinct categories, subject to the actual JD's alternatives and examples.
Schema 2 field structure is unchanged; prompt 4 and 5 are readable. The active
`PROMPT_VERSION` also supplies evaluation metadata. No migration or extra call is needed.
These are prompt instructions, not new deterministic semantic validators; no v5 live
accuracy improvement is claimed.

한 번의 호출 안에서 추출·판정·근거 선택의 책임을 분리했습니다. 반복 요건은 명시적 중요도와
추가 조건을 보존하며 통합하되 우대 조건을 필수로 승격하지 않습니다. 출근·이주·출장 조건은
career matching에서 제외하며 법적 취업 자격으로 오분류하지 않습니다. 실제 업무와 기간을
우선 근거로 선택하고 결제/구독·LLM 통합/학습·일반 활용/agentic 개발을 구분합니다.
Schema 2 필드와 Backend 검증 구조는 유지하고 prompt 4/5를 모두 읽습니다. Evaluation도
공통 실행 버전을 사용합니다. Migration·추가 호출은 없으며 의미적 개선은 아직 검증하지 않았습니다.

## Prompt v6 update / v6 적용

The supplied v6 prompt is preserved verbatim. It orders extraction, evidence selection
and assessment inside the same single call, using factual assessability rather than
subjective traits as its inclusion criterion. Schema 2 reads prompt 4/5/6; schema 1
reads prompt 1/2/3. No deterministic evidence checks, API fields, queue or budget policies
changed. The earlier v5 scope section above is historical. Evaluation metadata already
uses the engine's active `PROMPT_VERSION`. See the [gold-policy review](../backend/evaluations/PROMPT_V6_REVIEW.md).
No live semantic improvement has been established.

제공된 v6 원문은 수정 없이 보존했습니다. 한 번의 호출에서 추출→근거 선택→판정을 수행하며
주관적 성향이 아닌 사실적 평가 가능성을 추출 기준으로 사용합니다. schema 2의 prompt 4/5/6과
schema 1의 prompt 1/2/3을 읽습니다. 기존 Backend 검증·API 필드·큐·예산은 유지합니다.
위 v5 변경 설명은 과거 기록이며, 실제 평가 정확도 개선을 주장하지 않습니다.

## Prompt v7 update / v7 적용

The supplied v7 text is preserved verbatim. Relative to v5, only the requirement
extraction section changes; assessment and evidence-selection wording is unchanged.
Concrete work activities, demonstrable capabilities and explicit experience contexts
remain eligible, while subjective claims are excluded independently of the supplied CV.
Schema 1 reads prompts 1–3; schema 2 reads prompts 4–7. Evaluation metadata continues
using the same active `PROMPT_VERSION`. All preceding v5/v6 policy notes are historical.
No fixture, gold label, baseline, worker or call-budget policy changed. No live call was made.

제공된 v7 원문을 그대로 유지했습니다. v5와 비교해 추출 섹션 외 문구가 동일하며 구체적인
업무 활동·입증 가능한 역량·명시적 경험 맥락을 포함하고 주관적 주장을 제외합니다.
기존 v1~v6 결과 조회와 schema 2를 유지합니다. 위 v5/v6 정책 설명은 과거 기록이며
기대값·baseline·비동기 처리·예산은 변경하지 않았습니다. 실제 의미 정확성은 검증하지 않았습니다.
