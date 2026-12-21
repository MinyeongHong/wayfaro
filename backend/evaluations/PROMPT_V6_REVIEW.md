# Prompt v6 expectation review / 기대값 검토

This review covers all 33 existing synthetic cases / 72 expected requirements
(original 23/56 plus focused 10/16). No fixture, expected label, gold evidence,
baseline or existing report was modified. It is a policy review, not live model evaluation.

## Items requiring a policy decision

| Cases / gold item | Existing expectation | Reason to review before scoring v6 |
|---|---|---|
| `ai_fullstack_en`, `ai_fullstack_ko` / `A11` | Extract professional communication skills in both Korean and English; MATCHED | V6 explicitly excludes generic communication/abstract interpersonal qualities, but includes factual knowledge and proficiency. This sentence combines communication quality with named languages. Decide whether it is an excluded subjective quality or an assessable language qualification; the two interpretations imply different extraction expectations. The shared `expected/ai_fullstack.json` item affects both cases. |
| `V409` / `V409_q5`, associated `V409_d7` | Extract ability to align requirements with departments as a MATCHED requirement; also retain the future alignment duty | Review whether the qualification is a concrete professional activity or a subjective ability, and whether it is distinct from the explicitly stated future duty. V6 retains concrete activity and distinct qualifications/duties but excludes abstract behavior and duplicate propositions. This is a boundary case, not an automatic instruction to remove either item. |

No existing expectation was found consisting solely of the prompt's unambiguous
excluded examples (passion, generic excellent communication without context,
proactive personality, product mindset or thriving in fast-paced environments).
Consequently no unconditional expected-label edit is justified by this static review.
A11 is the highest-priority possible extraction-policy conflict; the explicit language
context prevents treating the exclusion as automatically certain.

If a policy decision excludes an item, its extraction expectation must be reconsidered;
changing MATCHED to UNVERIFIED would still wrongly require extraction. Do not edit the
shared historical dataset retroactively: consider a separately approved, versioned
expectation set. Preserve historical v3/v4 comparisons and report the active gold policy.

## Expectations that remain meaningful

- Startup/founding experience (`A10`, `B13`, `E12/E13`) is factual role/context experience,
  not automatically excluded mindset. V6 explicitly includes high-growth startup experience.
- `V409_q8` states German knowledge for support: language knowledge is not automatically
  excluded just because it is used for communication. Review scope rather than blacklist words.
- The technical/domain, duration, provenance, cumulative/alternative and illustrative
  cases remain assessable requirements. Their existing statuses are not changed here.
- `V408` retains its compound requirement gold. Model splitting can still produce
  ambiguous alignment; that does not establish a label error.
- Responsibilities are still actual future work, not candidate personality assessments.
  Existing duty gold remains unchanged; do not delete collaboration duties merely
  because an abstract interpersonal qualification would be excluded.

## Scoring and coverage limitations

Existing classification scores include only completed, uniquely aligned expected
requirements. A policy-excluded but still gold-listed requirement appears as missing
extraction, not automatically FN. Accuracy can therefore rise while its denominator
shrinks and extraction coverage falls. Such results need policy-aware manual review,
not an automatic conclusion that v6 improved or regressed.

The current dataset has little explicit coverage of subjective requirements inside
Must-haves, narrative factual-vs-subjective mixtures and mixed work-arrangement clauses.
Prompt-presence tests cover instruction integrity only. A future, separately approved
semantic dataset should cover these boundaries; this update creates no new gold labels.

## 한국어

기존 33사례·기대 요건 72개(기존 23/56 + focused 10/16)를 검토했습니다. 실제 모델 호출은
하지 않았으며 fixture·기대 판정·gold evidence·baseline·기존 결과를 변경하지 않았습니다.

우선 검토 대상은 영문/국문 Full-stack의 공통 `A11`입니다. v6는 일반적인 커뮤니케이션
품질을 제외하지만 언어 지식·숙련도는 평가 가능한 자격으로 포함합니다. 이 요건은 두 요소가
섞여 있어 ‘추상적 품질 제외’와 ‘한국어·영어 역량 포함’ 중 어느 정책을 적용할지 결정이
필요합니다. 공유 expected 파일 한 항목이 두 사례에 영향을 줍니다.

`V409_q5`와 `V409_d7`도 구체적인 요구사항 조율 활동과 추상적 능력의 경계, 명시적인 자격과
향후 업무의 중복 여부를 검토해야 합니다. v6가 구체적 업무 경험을 포함하고 명시적으로 다른
자격·업무를 함께 보존하므로 무조건 삭제할 항목은 아닙니다. 독일어 지식 `V409_q8`이나
스타트업 경험 `A10/B13/E12/E13`도 단어만으로 주관적 성향으로 취급하면 안 됩니다.

명백히 제외하도록 적힌 열정·일반적 성격·마인드셋만으로 구성된 기존 gold는 발견하지
못했습니다. 따라서 정적 검토만으로 무조건 변경해야 한다고 확정할 기대 판정은 없습니다.
정책상 제외하기로 결정한다면 MATCHED를 UNVERIFIED로 바꾸는 것이 아니라 추출 gold의
포함 여부를 검토해야 합니다. 과거 데이터의 소급 변경보다는 별도 승인된 버전별 기대값이
적절하며, 이번 작업에서는 어떤 기대값도 수정하지 않았습니다.

현재 evaluator는 유일하게 연결된 요건만 판정 분모에 포함합니다. 정책상 제외된 요건이
과거 gold에 남으면 missing extraction으로 나타나며 자동 FN이 되지 않습니다. 판정 정확도
분모가 줄어드는 동시에 coverage가 떨어질 수 있으므로 수치를 직접적인 개선 근거로
사용하면 안 됩니다. V408 분할·alignment ambiguity와 실제 근거의 의미적 관련성도 별도
검토가 필요합니다. 새 추출 정책의 실제 정확성은 이번 mock 테스트로 증명하지 않습니다.
