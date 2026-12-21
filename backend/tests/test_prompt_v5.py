"""Prompt intent/read compatibility contracts; no assertion of live semantic accuracy."""
import pytest
from pydantic import TypeAdapter, ValidationError

from app.services.matching.pipeline import PROMPT_VERSION, run_match
from app.services.matching.schemas import AnalysisResult, MatchingSelection
from test_match_engine import CV, JD, MockLLM


def test_current_generation_and_schema2_read_compatibility_without_rewriting():
    result = run_match(CV, JD, MockLLM())
    assert result.prompt_version == PROMPT_VERSION == '7'
    assert result.schema_version == '2'
    for version in ('4', '5', '6', '7'):
        payload = {**result.model_dump(mode='json'), 'prompt_version': version}
        parsed = TypeAdapter(AnalysisResult).validate_python(payload)
        assert parsed.model_dump(mode='json') == payload
    for version in ('3', '8', 7):
        with pytest.raises(ValidationError):
            TypeAdapter(AnalysisResult).validate_python({**result.model_dump(), 'prompt_version': version})


def test_generation_schema_is_unchanged_and_does_not_add_exclusion_or_reason_fields():
    schema = MatchingSelection.model_json_schema()
    assert set(schema['properties']) == {'extraction', 'comparison'}
    assert set(schema['$defs']['Extraction']['properties']) == {
        'requirements', 'responsibilities', 'excluded_eligibility_evidence_ids'}
    assert set(schema['$defs']['AssessmentSelection']['properties']) == {
        'requirement_id', 'status', 'cv_evidence_ids'}
    assert schema['$defs']['RequirementSelection']['properties']['jd_evidence_ids']['maxItems'] == 5
    assert schema['$defs']['AssessmentSelection']['properties']['cv_evidence_ids']['maxItems'] == 8
    assert schema['$defs']['ResponsibilitySelection']['additionalProperties'] is False
