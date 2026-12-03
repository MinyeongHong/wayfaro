# Prompt v3/v4 public baseline artifacts

[English](#english) | [한국어](#한국어)

## English

These artifacts preserve the two synthetic Dataset 1.0.0 runs for
`gemini-3.1-flash-lite`, prompt version 3 and API schema version 1.

| Public artifact | Original local report |
|---|---|
| [Run 1](prompt_v3_run_1.json) | `../reports/20261127T163540604717Z.json` |
| [Run 2](prompt_v3_run_2.json) | `../reports/20261127T165044439096Z.json` |

Every JSON field/value was reviewed. Case/document references, expected decisions,
notes and JD anchors were checked against the repository's synthetic fixtures.
Generated requirement text matches source JD text or the expected requirement wording.
No API keys, DB URLs, personal contact details, private machine paths, authentication
headers, raw provider responses or real-user documents were found. Public model names,
execution limits, timings and numeric token usage are retained for reproducibility.

One explanatory note in each original contained the entire one-sentence synthetic
E20 CV. The public copies omit **`/cases/22/expected/0/notes/0`**, the `Related evidence:`
note, to avoid publishing a full CV even in this synthetic case. The remaining E20
reason and fixture reference preserve the explanation. All other fields, case results,
metrics, denominators, timings and token usage are unchanged. No metrics were recomputed
or reinterpreted for publication. Original reports and the `reports/` ignore policy remain unchanged.

Range validity is deterministic source validation; it does not establish semantic
relevance. Both runs still omit E20's related evidence. See the [evaluation guide](../README.md)
for denominators, false negatives, provider failures and interpretation limits.
These are fixed reviewed artifacts, not automatic exports of future reports. Future
reports require a separate content review before being added here.

## 한국어

Dataset 1.0.0, `gemini-3.1-flash-lite`, prompt version 3, API schema version 1의
합성 데이터 실행 두 건을 보존합니다.

| 공개 artifact | 원본 로컬 보고서 |
|---|---|
| [실행 1](prompt_v3_run_1.json) | `../reports/20261127T163540604717Z.json` |
| [실행 2](prompt_v3_run_2.json) | `../reports/20261127T165044439096Z.json` |

모든 JSON 필드와 값을 검토했습니다. 사례·문서 참조, 기대 판정, 노트와 JD anchor를
저장소의 합성 fixture와 대조했습니다. 생성된 요구사항 text는 JD 원문 또는 기대 문구와
일치합니다. API key, DB URL, 개인 연락처, 비공개 머신 경로, 인증 헤더, raw provider response,
실제 사용자 문서는 발견되지 않았습니다. 공개 모델명·실행 제한·시간·숫자 token usage는
재현성을 위해 유지합니다.

원본마다 E20의 설명 노트에 한 문장짜리 합성 CV 전체가 들어 있어 공개 사본에서
**`/cases/22/expected/0/notes/0`**의 `Related evidence:` 노트만 제거했습니다.
나머지 E20 이유와 fixture 참조는 유지합니다. 그 외 필드·사례 결과·평가 수치·분모·시간·
token usage는 원본과 동일하며 공개를 위해 재계산하거나 의미를 바꾸지 않았습니다.
원본 보고서와 `reports/` gitignore 정책도 그대로 유지합니다.

Evidence range validity는 결정론적 원문 검증이며 의미적 근거 적합성을 보장하지 않습니다.
E20 관련 근거 누락도 두 보고서에 그대로 남습니다. 분모, False Negative, 공급자 오류와
해석의 한계는 [Evaluation 안내](../README.md)를 참고하세요. 향후 생성 보고서가 자동으로
공개되는 구조가 아니며 새 artifact는 별도 내용 검토 후 추가해야 합니다.

## Prompt v4 publication / 공개 기록

| Public artifact | Original local report |
|---|---|
| [Focused](prompt_v4_focused.json) | `../reports/20261203T094948849455Z.json` |
| [Full](prompt_v4_full.json) | `../reports/20261203T100419817274Z.json` |

All JSON structures and string values were reviewed against the synthetic fixtures,
normalized reporting contract and secret/contact/path patterns. They contain synthetic
JD anchors and normalized requirement/duty text, not private Salesforce documents,
full CVs, API keys, DB URLs, authentication headers, raw provider responses or private
machine configuration. Public model/version names, numeric usage and timings are retained.
Focused is unchanged. Full omits only `/cases/22/expected/0/notes/0`, the E20
`Related evidence:` note containing its complete one-sentence synthetic CV. Metrics,
judgments, ranges, failures and all other fields are unchanged. Original reports,
v3 baselines and the reports ignore policy are preserved. Future reports still need review.

두 보고서의 JSON 구조와 모든 문자열 값을 합성 fixture·정규화 보고서 계약 및
secret/연락처/경로 패턴과 대조했습니다. 합성 JD anchor와 정규화 요건·업무 문구는
포함되지만 실제 Salesforce 문서·CV 전문·API key·DB URL·인증 헤더·공급자 원본
응답·비공개 환경 설정은 포함하지 않습니다. 공개 모델·버전·숫자 usage·시간은 유지합니다.
Focused는 원본과 동일하고 Full은 한 문장짜리 합성 CV 전체가 든 E20 노트
`/cases/22/expected/0/notes/0`만 제거했습니다. 수치·판정·범위·실패 등은 변경하지
않았습니다. 원본·v3 baseline·reports ignore 정책을 유지합니다.
