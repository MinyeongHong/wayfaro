"""Prompt intent/read compatibility contracts; no assertion of live semantic accuracy."""
import pytest
from pydantic import TypeAdapter, ValidationError

from app.services.matching.pipeline import MATCHING_PROMPT, PROMPT_VERSION, run_match
from app.services.matching.schemas import AnalysisResult, MatchingSelection
from test_match_engine import CV, JD, MockLLM


def test_v5_generation_and_v4_read_compatibility_without_rewriting():
    result = run_match(CV, JD, MockLLM())
    assert result.prompt_version == PROMPT_VERSION == '5'
    assert result.schema_version == '2'
    for version in ('4', '5'):
        payload = {**result.model_dump(mode='json'), 'prompt_version': version}
        parsed = TypeAdapter(AnalysisResult).validate_python(payload)
        assert parsed.model_dump(mode='json') == payload
    for version in ('3', '6', 5):
        with pytest.raises(ValidationError):
            TypeAdapter(AnalysisResult).validate_python({**result.model_dump(), 'prompt_version': version})


def test_extraction_assessment_and_selection_have_separate_responsibilities():
    headings = ['1. EXTRACTION', '2. ASSESSMENT', '3. EVIDENCE SELECTION', 'OUTPUT CHECK']
    assert [MATCHING_PROMPT.index(h) for h in headings] == sorted(MATCHING_PROMPT.index(h) for h in headings)
    for phrase in ['Section headings are contextual clues, not filters',
                   'Include narrative expectations as well as bullets',
                   'A value label alone is insufficient',
                   'Do not paraphrase a qualification into a new responsibility',
                   'same underlying requirement when repeated in narrative paragraphs',
                   'Apply explicit importance', 'Preserve additional',
                   'Do not promote\n  a preferred extension into a required condition',
                   'Keep genuinely distinct or incompatible propositions']:
        assert phrase in MATCHING_PROMPT


def test_working_conditions_are_not_career_or_eligibility_assessments():
    for phrase in ['onsite/hybrid/remote attendance, relocation',
                   'willingness and willingness or availability to travel',
                   'Do not assess them and do not mislabel these logistics as work eligibility',
                   'retain only the career\nproposition',
                   'work-authorization clauses only in\nexcluded_eligibility_evidence_ids']:
        assert phrase in MATCHING_PROMPT


def test_category_boundaries_and_preferred_direct_evidence_are_explicit():
    for phrase in ['Payment processing or payment-gateway integration alone does not establish subscription',
                   'LLM API integration does not establish model training or fine-tuning',
                   'General LLM use, a chatbot or an LLM API integration does not by itself establish',
                   'These distinctions do not create extra requirements',
                   'Prefer specific, attributable work or project descriptions',
                   'do not prefer them over more direct relevant work',
                   'Dates alone are insufficient',
                   'A broad shared domain,\ngeneric transferable skill or incidental keyword is not enough',
                   'Return cv_evidence_ids=[] when no meaningfully related evidence exists']:
        assert phrase in MATCHING_PROMPT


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
