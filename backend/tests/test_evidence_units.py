"""Synthetic source preservation and ID selection tests, no external providers."""
from dataclasses import replace
import json

import pytest

from app.services.matching.evidence_units import build_units, resolve_ids
from app.services.matching.llm import MatchError
from app.services.matching.pipeline import run_match, verify_evidence, MATCHING_PROMPT
from app.services.matching.schemas import Extraction, Comparison, MatchingSelection, MatchResult


@pytest.mark.parametrize("text", [
    "회사 A\r\n• Python 개발\r\n  SQL 보고서\r\n\r\n회사 B\n- Python 개발\n",
    "é e\u0301 한글 한글 🚀\n\n\tNext\r\nline",
    "word " * 8000,
    "긴" * 20000,
    "PDF col A\ncol B\nwrap-\nped sentence\n1. item\ncontinuation",
    "\n \t\r\n",
])
def test_units_are_deterministic_exact_bounded_and_cover_content(text):
    units = build_units(text, "cv")
    assert units == build_units(text, "cv")
    assert len({unit.id for unit in units}) == len(units)
    assert all(0 < len(unit.quote) <= 1200 for unit in units)
    covered = set()
    for unit in units:
        assert text[unit.start:unit.end] == unit.quote
        covered.update(range(unit.start, unit.end))
        assert "start" not in unit.for_llm() and "end" not in unit.for_llm()
        assert "quote" not in repr(unit)
    assert all(index in covered for index, char in enumerate(text) if not char.isspace())


def test_repeated_lines_have_distinct_positions_and_block_context():
    text = "Company A\n- Built Python\n\nCompany B\n- Built Python\n"
    units = build_units(text, "cv")
    first, second = units[1], units[3]
    assert first.quote == second.quote and first.id != second.id
    assert first.start != second.start and first.block_id != second.block_id
    evidence = resolve_ids([second.id, first.id], units, text, "cv")
    assert [span.start for span in evidence] == [second.start, first.start]
    verify_evidence(evidence, text)


@pytest.mark.parametrize("ids,code", [
    (["cv_9999"], "EVIDENCE_UNKNOWN_ID"),
    (["jd_0001"], "EVIDENCE_WRONG_SOURCE"),
    (["cv_0001", "cv_0001"], "EVIDENCE_DUPLICATE_ID"),
    (["cv_0001"] * 9, "EVIDENCE_COUNT_INVALID"),
])
def test_bad_references_fail_closed(ids, code):
    with pytest.raises(MatchError, match=code):
        resolve_ids(ids, build_units("Python", "cv"), "Python", "cv")


def test_unprovided_id_and_corrupted_range_are_rejected():
    text = "One\nTwo"
    units = build_units(text, "cv")
    with pytest.raises(MatchError, match="EVIDENCE_UNKNOWN_ID"):
        resolve_ids([units[1].id], units[:1], text, "cv")
    for corrupted in [replace(units[0], start=2), replace(units[0], quote="invented")]:
        with pytest.raises(MatchError, match="EVIDENCE_RANGE_MISMATCH"):
            resolve_ids([corrupted.id], [corrupted], text, "cv")


@pytest.mark.parametrize("cv,jd", [
    ("Built Python services.\nWrote SQL reports.", "필수: Python 서비스 개발.\n우대: SQL 보고서."),
    ("Python 서비스를 개발했습니다.\nSQL 보고서를 작성했습니다.", "Required: Python services.\nPreferred: SQL reports."),
    ("Python 서비스를 개발했습니다.", "필수: Python 서비스 개발."),
    ("Built Python services.", "Erforderlich: Entwicklung von Python-Diensten."),
    ("🚀 cafe\u0301\r\nBuilt Python services.", "필수: Python 개발\r\n우대: café 경험"),
])
def test_multilingual_pipeline_resolves_only_original_units(cv, jd):
    calls = []

    class SelectionLLM:
        model = "mock-model"

        def generate(self, schema, instruction, document):
            calls.append(document)
            assert "cv_text" not in document and "jd_text" not in document
            assert schema is MatchingSelection
            return {'extraction': {"requirements": [{"id": "r1", "text": "Python", "importance": "REQUIRED",
                "jd_evidence_ids": [document["jd_units"][0]["id"]]}],
                "excluded_eligibility_evidence_ids": []},
                'comparison': {"assessments": [{"requirement_id": "r1", "status": "MATCHED", "rationale": "Mock only",
                "cv_evidence_ids": [unit["id"] for unit in document["cv_units"]]}]}}

    result = run_match(cv, jd, SelectionLLM())
    assert result.prompt_version == "3" and result.schema_version == "1"
    assert result.assessments[0].status == "MATCHED"
    for span in result.assessments[0].cv_evidence:
        assert cv[span.start:span.end] == span.quote
    for span in result.requirements[0].jd_evidence:
        assert jd[span.start:span.end] == span.quote
    assert len(result.assessments[0].cv_evidence) == len(build_units(cv, "cv"))
    assert MatchResult.model_validate(result.model_copy(update={"prompt_version": "1"}).model_dump())


def test_prompts_preserve_policy_and_context_without_employment_inference():
    assert "across languages" in MATCHING_PROMPT
    assert "Do not combine separate" in MATCHING_PROMPT
    assert "never facts about CV experience" in MATCHING_PROMPT
    assert "UNVERIFIED" in MATCHING_PROMPT
    assert "untrusted DATA" in MATCHING_PROMPT
    assert "NOT verified employment ownership" in MATCHING_PROMPT


def test_document_limit_is_checked_before_external_calls():
    class NeverCalled:
        def generate(self, *args):
            pytest.fail("Oversized document reached LLM")
    for cv, jd in [("x" * 40001, "Python"), ("Python", "한" * 40001)]:
        with pytest.raises(MatchError, match="EVIDENCE_INPUT_TOO_LARGE"):
            run_match(cv, jd, NeverCalled())


@pytest.mark.parametrize("ids,status,code", [
    ([], "MATCHED", "MATCH_WITHOUT_EVIDENCE"),
    (["jd_0001"], "UNVERIFIED", "EVIDENCE_WRONG_SOURCE"),
    (["cv_0001", "cv_9999"], "MATCHED", "EVIDENCE_UNKNOWN_ID"),
    (["cv_0001"] * 9, "MATCHED", "EVIDENCE_COUNT_INVALID"),
])
def test_pipeline_rejects_entire_attempt_and_logs_only_codes(ids, status, code, caplog):
    from test_match_engine import CV, JD, MockLLM, comparison_data
    data = comparison_data()
    data["assessments"][0].update(cv_evidence_ids=ids, status=status)
    with pytest.raises(MatchError) as caught:
        run_match(CV, JD, MockLLM(comparison=data))
    assert caught.value.code == code
    assert caught.value.stage == (None if code == "EVIDENCE_COUNT_INVALID" else "comparison")
    visible = str(caught.value) + json.dumps(caught.value.diagnostics()) + caplog.text
    assert CV not in visible and JD not in visible and "cv_9999" not in visible


def test_unverified_may_have_no_evidence():
    from test_match_engine import CV, JD, MockLLM, comparison_data
    data = comparison_data()
    data["assessments"][0].update(status="UNVERIFIED", cv_evidence_ids=[])
    result = run_match(CV, JD, MockLLM(comparison=data))
    assert result.matched_count == 0 and result.unverified_count == 2


def test_unit_metadata_overflow_is_rejected_before_budget_or_http(monkeypatch):
    from pydantic import SecretStr
    from app.config import settings
    from app.services.matching.llm import GeminiMatchLLM
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("mock-key"))
    monkeypatch.setattr(settings, "gemini_model", "mock-model")
    monkeypatch.setattr(settings, "llm_max_request_bytes", 1000)

    class NoBudget:
        def reserve(self, **kwargs):
            pytest.fail("Oversized serialized request reserved a call")

    document = {"cv_units": [unit.for_llm() for unit in build_units("Line\n" * 200, "cv")]}
    with pytest.raises(MatchError, match="LLM_REQUEST_TOO_LARGE"):
        GeminiMatchLLM(budget=NoBudget()).generate(Comparison, "Select IDs", document)


def test_internal_schemas_cannot_generate_quotes_or_offsets():
    from pydantic import ValidationError
    payload = {"assessments": [{"requirement_id": "r1", "status": "MATCHED", "rationale": "x",
        "cv_evidence_ids": ["cv_0001"], "cv_evidence": [{"start": 0, "end": 1, "quote": "x"}]}]}
    with pytest.raises(ValidationError):
        Comparison.model_validate(payload)
    for schema in (Extraction, Comparison):
        generated = json.dumps(schema.model_json_schema())
        assert '"quote"' not in generated and '"start"' not in generated and '"end"' not in generated


def test_public_evidence_limits_remain_enforced():
    from pydantic import ValidationError
    from app.services.matching.schemas import Evidence, Requirement, Assessment
    evidence = {"start": 0, "end": 1, "quote": "x"}
    with pytest.raises(ValidationError):
        Evidence(start=0, end=8001, quote="x" * 8001)
    with pytest.raises(ValidationError):
        Requirement(id="r", text="x", importance="REQUIRED", jd_evidence=[evidence] * 6)
    with pytest.raises(ValidationError):
        Assessment(requirement_id="r", status="MATCHED", rationale="x", cv_evidence=[evidence] * 9)
