"""Legacy read contracts and current analysis contracts; no confirmed CV or skill gaps."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

POLICY_VERSION = "cv-match-gemini-1"
CLAUDE_POLICY_VERSION = "cv-match-claude-1"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, strict=True)


class AnalysisCreate(StrictModel):
    cv_text: str = Field(min_length=30, max_length=40000, repr=False)
    jd_text: str = Field(min_length=30, max_length=40000, repr=False)
    consent: Literal[True]
    policy_version: Literal["cv-match-gemini-1", "cv-match-claude-1"]

    @field_validator("consent", mode="before")
    @classmethod
    def explicit_consent(cls, value):
        if value is not True:
            raise ValueError("Explicit boolean consent is required")
        return value

    @field_validator("cv_text", "jd_text")
    @classmethod
    def valid_document(cls, value):
        if len(value.strip()) < 30 or "\x00" in value:
            raise ValueError("Document must contain at least 30 non-padding characters and no NUL")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("Document must be valid Unicode") from None
        return value  # Never normalize Unicode or line endings: offsets refer to this exact string.


class Evidence(StrictModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quote: str = Field(min_length=1, max_length=8000)


class Requirement(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2000)
    importance: Literal["REQUIRED", "PREFERRED", "UNSPECIFIED"]
    jd_evidence: list[Evidence] = Field(min_length=1, max_length=5)


# Internal generation contracts select request-local IDs, not source strings/positions.
class RequirementSelection(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2000)
    importance: Literal["REQUIRED", "PREFERRED", "UNSPECIFIED"]
    jd_evidence_ids: list[str] = Field(min_length=1, max_length=5)


class ResponsibilitySelection(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2000)
    jd_evidence_ids: list[str] = Field(min_length=1, max_length=5)


class Responsibility(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2000)
    jd_evidence: list[Evidence] = Field(min_length=1, max_length=5)


class Extraction(StrictModel):
    responsibilities: list[ResponsibilitySelection] = Field(max_length=60)
    requirements: list[RequirementSelection] = Field(max_length=60)
    excluded_eligibility_evidence_ids: list[str] = Field(max_length=30)


class LegacyAssessment(StrictModel):
    requirement_id: str
    status: Literal["MATCHED", "UNVERIFIED"]
    rationale: str = Field(min_length=1, max_length=2000)
    cv_evidence: list[Evidence] = Field(max_length=8)


class Assessment(StrictModel):
    requirement_id: str
    status: Literal["MATCHED", "UNVERIFIED"]
    cv_evidence: list[Evidence] = Field(max_length=8)


class AssessmentSelection(StrictModel):
    requirement_id: str
    status: Literal["MATCHED", "UNVERIFIED"]
    cv_evidence_ids: list[str] = Field(max_length=8)


class Comparison(StrictModel):
    assessments: list[AssessmentSelection] = Field(max_length=60)


class MatchingSelection(StrictModel):
    """One provider response, with separate extraction and assessment objects."""
    extraction: Extraction
    comparison: Comparison


class LegacySuggestion(StrictModel):
    requirement_id: str
    kind: Literal["HIGHLIGHT_EXISTING_EVIDENCE", "ASK_CONFIRMATION"]
    text: str
    cv_evidence: list[Evidence]
    question: str | None


class LegacyMatchResult(StrictModel):
    schema_version: Literal["1"]
    requirements: list[Requirement]
    assessments: list[LegacyAssessment]
    excluded_eligibility_evidence: list[Evidence]
    cv_suggestions: list[LegacySuggestion]
    matched_count: int
    unverified_count: int
    score: None
    work_eligibility: Literal["NOT_ASSESSED"]
    limitations: list[str]
    provider: Literal["openai", "gemini"]
    model: str
    prompt_version: Literal["1", "2", "3"]


class MatchResult(StrictModel):
    schema_version: Literal["2"]
    prompt_version: Literal["4", "5", "6", "7"]
    requirements: list[Requirement]
    responsibilities: list[Responsibility]
    assessments: list[Assessment]
    excluded_eligibility_evidence: list[Evidence]
    matched_count: int
    unverified_count: int
    score: None
    work_eligibility: Literal["NOT_ASSESSED"]
    limitations: list[str]
    provider: Literal["gemini", "claude"]
    model: str


# Old persisted JSON is read as-is; new results never contain suggestions or rationale.
AnalysisResult = Annotated[LegacyMatchResult | MatchResult, Field(discriminator="schema_version")]


class AnalysisAccepted(StrictModel):
    analysis_id: UUID
    task_id: UUID
    status: str
    status_url: str
    expires_at: datetime
    csrf_token: str


class AnalysisView(StrictModel):
    analysis_id: UUID
    task_id: UUID
    status: str
    expires_at: datetime
    result: AnalysisResult | None
    error: dict[str, str] | None
