"""Synthetic v4 dataset contracts on the current engine, not proof of actual model semantic accuracy."""

import copy

import pytest
from pydantic import TypeAdapter, ValidationError

from app.services.matching.evidence_units import build_units
from app.services.matching.llm import MatchError
from app.services.matching.pipeline import MATCHING_PROMPT, run_match
from app.services.matching.schemas import AnalysisResult, MatchingSelection
from evaluations.schemas import FIXTURES, document_text, load_dataset
from evaluations.evaluator import evaluate
from evaluations.reporting import actual_summary, make_report
from evaluations.runner import CallCounter, run_case, safe_failure
from test_match_engine import CV, JD, MockLLM, legacy_payload


def focused():
    return load_dataset(FIXTURES / "prompt_v4")


def payload(case, dataset):
    cv = document_text(dataset.documents[case.cv], FIXTURES)
    jd = document_text(dataset.documents[case.jd], FIXTURES)
    jd_units = build_units(jd, "jd")

    def ids(quotes):
        return [
            unit.id for unit in jd_units if any(quote in unit.quote for quote in quotes)
        ]

    return (
        {
            "extraction": {
                "requirements": [
                    {
                        "id": item.id,
                        "text": item.requirement,
                        "importance": item.importance or "UNSPECIFIED",
                        "jd_evidence_ids": ids(item.jd_quotes),
                    }
                    for item in case.expected
                ],
                "responsibilities": [
                    {
                        "id": item.id,
                        "text": item.text,
                        "jd_evidence_ids": ids(item.jd_quotes),
                    }
                    for item in (case.responsibilities or [])
                ],
                "excluded_eligibility_evidence_ids": [
                    unit.id for unit in jd_units if "Arbeitserlaubnis" in unit.quote
                ],
            },
            "comparison": {
                "assessments": [
                    {
                        "requirement_id": item.id,
                        "status": item.expected_status,
                        "cv_evidence_ids": ["cv_0001"]
                        if item.expected_status == "MATCHED"
                        else [],
                    }
                    for item in case.expected
                ]
            },
        },
        cv,
        jd,
    )


class MockSelection:
    provider = "gemini"
    model = "mock-model"

    def __init__(self, value):
        self.value = value
        self.calls = 0

    def generate(self, schema, instruction, document):
        assert schema is MatchingSelection
        assert set(document) == {"cv_units", "jd_units"}
        self.calls += 1
        return self.value


@pytest.mark.parametrize("identifier", [f"V4{i:02}" for i in range(1, 11)])
def test_focused_contracts_use_one_call_and_keep_requirement_and_duty_denominators_separate(
    identifier,
):
    dataset = focused()
    case = next(c for c in dataset.cases if c.id == identifier)
    value, cv, jd = payload(case, dataset)
    llm = MockSelection(value)
    result = run_match(cv, jd, llm)
    assert (
        llm.calls == 1 and result.prompt_version == "7" and result.schema_version == "2"
    )
    assert not hasattr(result, "cv_suggestions")
    assert all(not hasattr(a, "rationale") for a in result.assessments)
    evaluation = evaluate(case, result, cv, jd)
    assert sum(evaluation["classification_counts"].values()) == len(case.expected)
    assert evaluation["responsibility_counts"]["expected"] == len(case.responsibilities)
    assert evaluation["responsibility_counts"]["aligned"] == len(case.responsibilities)
    for duty in result.responsibilities:
        assert set(duty.model_dump()) == {"id", "text", "jd_evidence"}
        for span in duty.jd_evidence:
            assert jd[span.start : span.end] == span.quote
    if identifier == "V409":
        assert len(result.requirements) == 8 and len(result.responsibilities) == 10
        assert result.excluded_eligibility_evidence
        assert (
            result.excluded_eligibility_evidence[0].quote.strip()
            == "Eine gültige Arbeitserlaubnis ist erforderlich."
        )
        assert all(
            "Arbeitserlaubnis" not in duty.text for duty in result.responsibilities
        )
    if identifier == "V410":
        assert (
            not result.assessments
            and result.matched_count == result.unverified_count == 0
        )
        assert len(result.responsibilities) == 2


@pytest.mark.parametrize(
    "change,code",
    [
        ("unknown", "EVIDENCE_UNKNOWN_ID"),
        ("source", "EVIDENCE_WRONG_SOURCE"),
        ("duplicate_id", "DUPLICATE_RESPONSIBILITY"),
        ("duplicate_evidence", "EVIDENCE_DUPLICATE_ID"),
        ("matching", "LLM_INVALID_OUTPUT"),
        ("importance", "LLM_INVALID_OUTPUT"),
        ("cv_evidence", "LLM_INVALID_OUTPUT"),
        ("empty", "EVIDENCE_COUNT_INVALID"),
    ],
)
def test_invalid_responsibility_rejects_entire_attempt(change, code):
    dataset = focused()
    case = next(c for c in dataset.cases if c.id == "V409")
    value, cv, jd = payload(case, dataset)
    duty = value["extraction"]["responsibilities"][0]
    if change == "unknown":
        duty["jd_evidence_ids"] = ["jd_missing"]
    if change == "source":
        duty["jd_evidence_ids"] = ["cv_0001"]
    if change == "duplicate_id":
        value["extraction"]["responsibilities"].append(copy.deepcopy(duty))
    if change == "duplicate_evidence":
        duty["jd_evidence_ids"] *= 2
    if change == "matching":
        duty["status"] = "MATCHED"
    if change == "importance":
        duty["importance"] = "REQUIRED"
    if change == "cv_evidence":
        duty["cv_evidence_ids"] = ["cv_0001"]
    if change == "empty":
        duty["jd_evidence_ids"] = []
    llm = MockSelection(value)
    with pytest.raises(MatchError) as caught:
        run_match(cv, jd, llm)
    assert caught.value.code == code and llm.calls == 1
    assert "Sie " not in str(caught.value)
    if code == "DUPLICATE_RESPONSIBILITY":
        assert safe_failure(caught.value)["kind"] == "responsibility_structure"


def test_responsibilities_are_returned_in_source_order():
    dataset = focused()
    case = next(c for c in dataset.cases if c.id == "V409")
    value, cv, jd = payload(case, dataset)
    value["extraction"]["responsibilities"].reverse()
    result = run_match(cv, jd, MockSelection(value))
    assert [d.id for d in result.responsibilities] == [
        d.id for d in case.responsibilities
    ]


def test_no_generated_rationale_suggestions_or_questions_are_accepted():
    dataset = focused()
    case = dataset.cases[0]
    original, cv, jd = payload(case, dataset)
    for key in ["rationale", "suggestions", "question"]:
        value = copy.deepcopy(original)
        value["comparison"]["assessments"][0][key] = "Generated advice"
        with pytest.raises(MatchError, match="LLM_INVALID_OUTPUT"):
            run_match(cv, jd, MockSelection(value))


def test_legacy_versions_are_read_without_new_defaults_or_data_rewriting():
    result = run_match(CV, JD, MockLLM())
    for version in ["1", "2", "3"]:
        legacy = legacy_payload(result, version)
        legacy["cv_suggestions"] = [
            {
                "requirement_id": "r2",
                "kind": "ASK_CONFIRMATION",
                "text": "Legacy suggestion",
                "question": "Legacy question?",
                "cv_evidence": [],
            }
        ]
        parsed = TypeAdapter(AnalysisResult).validate_python(legacy)
        assert parsed.model_dump(mode="json") == legacy
        assert parsed.schema_version == "1" and not hasattr(parsed, "responsibilities")
    assert TypeAdapter(AnalysisResult).validate_python(result.model_dump()) == result
    bad = result.model_dump()
    bad["prompt_version"] = "3"
    with pytest.raises(ValidationError):
        TypeAdapter(AnalysisResult).validate_python(bad)


def test_partial_evidence_false_positive_is_measured_not_hidden_by_range_validation():
    dataset = focused()
    case = dataset.cases[0]
    value, cv, jd = payload(case, dataset)
    value["comparison"]["assessments"][0].update(
        status="MATCHED", cv_evidence_ids=["cv_0001"]
    )
    result = run_match(cv, jd, MockSelection(value))
    evaluation = evaluate(case, result, cv, jd)
    assert evaluation["classification_counts"] == {"FP": 1}
    assert (
        evaluation["evidence_counts"]["range_valid"]
        == evaluation["evidence_counts"]["range_total"]
    )
    # Contract tests cannot prove actual Gemini understands cumulative requirements.


def test_responsibility_report_has_no_classification_and_separate_coverage():
    dataset = focused()
    case = next(c for c in dataset.cases if c.id == "V410")
    value, _, _ = payload(case, dataset)
    record = run_case(case, dataset, MockSelection(value), CallCounter(1))
    report = make_report(dataset, [record], {"mode": "mock"}, "mock-model")
    assert report["metrics"]["classification"]["accuracy"]["value"] is None
    assert report["metrics"]["responsibilities"]["coverage"]["value"] == 1
    assert report["metrics"]["responsibilities"]["exact_ranges"]["value"] == 1
    assert report["metrics"]["responsibilities"]["expected_empty"]["value"] is None
    assert all(
        set(item) == {"index", "text", "jd_ranges"}
        for item in record["actual"]["responsibilities"]
    )
    assert actual_summary(run_match(CV, JD, MockLLM()))["responsibilities"] == []


def test_prompt_covers_context_instead_of_punctuation_rules():
    for phrase in [
        "Commas, slashes, parentheses",
        "Cumulative conditions:",
        "Alternatives:",
        "Illustrative examples:",
        "Do not convert\nalternatives or examples into independent mandatory",
        "Flow alone does not establish",
        "at least one of Python",
        "overall career",
        "Responsibilities have JD evidence only",
        "even without section headings",
        "Do not return rationale, suggestions, confirmation questions",
    ]:
        assert phrase in MATCHING_PROMPT


def test_missing_responsibilities_reduce_only_responsibility_coverage():
    dataset = focused()
    case = next(c for c in dataset.cases if c.id == "V409")
    value, cv, jd = payload(case, dataset)
    value["extraction"]["responsibilities"].pop()
    result = run_match(cv, jd, MockSelection(value))
    evaluation = evaluate(case, result, cv, jd)
    assert sum(evaluation["classification_counts"].values()) == 8
    assert evaluation["responsibility_counts"]["missing"] == 1
    assert evaluation["responsibility_counts"]["aligned"] == 9
    assert evaluation["responsibility_counts"]["expected"] == 10


def test_responsibility_quotes_preserve_unicode_codepoints_and_crlf():
    jd = "Intro 🚀\r\nSie unterstützen Café-Anwender.\r\n"
    cv = "Supported users of an internal application."
    value = {
        "extraction": {
            "requirements": [],
            "excluded_eligibility_evidence_ids": [],
            "responsibilities": [
                {
                    "id": "d",
                    "text": "Anwender unterstützen",
                    "jd_evidence_ids": ["jd_0002"],
                }
            ],
        },
        "comparison": {"assessments": []},
    }
    result = run_match(cv, jd, MockSelection(value))
    evidence = result.responsibilities[0].jd_evidence[0]
    assert evidence.start == len("Intro 🚀\r\n")
    assert evidence.quote == "Sie unterstützen Café-Anwender.\r\n"
    assert jd[evidence.start : evidence.end] == evidence.quote
