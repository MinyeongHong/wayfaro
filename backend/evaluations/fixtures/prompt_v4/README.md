# Synthetic Prompt v4 focused dataset

These are newly authored synthetic examples, not the user's browser CV/JD or an actual
Salesforce vacancy. No real candidate/contact details are included. Original Dataset 1.0.0
and the v3 baseline artifacts remain unchanged.

10 cases, 16 expected requirements and 12 expected responsibilities:

| Cases | Coverage |
|---|---|
| V401 / V402 | Same comma-separated cumulative skills, partial / complete evidence |
| V403 | Illustrative cloud-platform examples |
| V404 | Natural-language "at least one" alternative |
| V405 | Shared duration across backend technologies, personal-project distinction |
| V406 | Ambiguous heterogeneous technology list with "etc." |
| V407 | Parentheses and slash within illustrative CRM automation examples |
| V408 | Reporting/dashboard slash plus a shared stakeholder-review condition |
| V409 | English CV, heading-free German JD: 8 qualifications, 10 duties, authorization exclusion |
| V410 | Heading-free duties only; no qualifications, marketing/benefits excluded |

V401–V408 explicitly expect no duties. Unannotated responsibilities in the original dataset
are not assumed absent. Requirement classification and responsibility coverage use separate
denominators. Exact German evidence is always resolved from the original JD.

Expected statuses describe semantic evaluation targets, not deterministic parser rules.
For example, the model may validly split a cumulative qualification into independent atomic
requirements. If the expected composite anchor cannot be uniquely aligned, the evaluator
records ambiguous alignment for review instead of forcing an accuracy score. Mock tests
verify contracts and reporting, not actual Gemini semantic correctness.

신규 합성 데이터만 추가했으며 사용자의 실제 브라우저 문서가 존재한다고 가정하지 않습니다.
기존 Atomic의 명시적 OR/AND 사례와 중복되지 않도록 자연어 목록과 문맥 조건에 집중합니다.
실제 모델 판단과 추출 누락 개선은 별도 승인 후 Live 평가로 확인해야 합니다.
