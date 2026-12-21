"""Persisted v6 read contract; v6's extraction wording is not the active v7 policy."""
from pydantic import TypeAdapter

from app.services.matching.pipeline import run_match
from app.services.matching.schemas import AnalysisResult
from test_match_engine import CV, JD, MockLLM


def test_stored_v6_result_is_read_without_rewriting_or_new_defaults():
    stored = run_match(CV, JD, MockLLM()).model_dump(mode='json')
    stored['prompt_version'] = '6'
    parsed = TypeAdapter(AnalysisResult).validate_python(stored)
    assert parsed.model_dump(mode='json') == stored
    assert parsed.schema_version == '2'
    assert not hasattr(parsed, 'cv_suggestions')
    assert all(not hasattr(item, 'rationale') for item in parsed.assessments)
