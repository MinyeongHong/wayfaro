"""Private CV comparison API. Temporary documents with anonymous ownership."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session
from app.api.dependencies import get_db
from app.config import settings
from app.models.core import BackgroundJob
from app.services.matching.schemas import AnalysisAccepted, AnalysisCreate, AnalysisView
from app.services.matching.llm import MatchError
from app.services.matching.providers import ensure_configured, provider_policy
from app.services.matching.storage import create_request, owned_analysis, check_csrf, remove_analysis

router = APIRouter(prefix="/api/v1")


@router.get("/analyses/policy")
def analysis_policy(response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        policy = provider_policy()
    except MatchError:
        raise HTTPException(503, "LLM is not configured") from None
    return {**policy, "consent_required": True,
            "retention_hours": settings.cv_match_retention_hours, "session_retention_days": 7,
            "deletion_notice": "만료 즉시 조회와 새 LLM 호출을 차단합니다. Worker가 실행 중이면 주기적으로 DB에서 삭제하며 백업·외부 제공자 보관은 별도입니다.",
            "limits": {"max_document_characters": 40000, "max_request_bytes": 350000,
                       "analyses_per_session": settings.cv_match_session_limit,
                       "global_daily_requests": settings.cv_match_global_daily_limit},
            "score": None, "work_eligibility": "NOT_ASSESSED"}


@router.post("/analyses", status_code=202, response_model=AnalysisAccepted)
def create_analysis(body: AnalysisCreate, request: Request, response: Response, db: Session = Depends(get_db)):
    if not settings.llm_calls_enabled:
        raise HTTPException(503, "Generation is temporarily disabled")
    try:
        policy = provider_policy()
        if body.policy_version != policy['policy_version']:
            raise HTTPException(409, "Consent policy changed; review the current policy")
        ensure_configured()
    except MatchError:
        raise HTTPException(503, "LLM is not configured") from None
    analysis, task, csrf = create_request(db, request, response, body)
    response.headers["Cache-Control"] = "no-store"
    return AnalysisAccepted(analysis_id=analysis.id, task_id=task.id, status=task.status,
        status_url=f"/api/v1/analyses/{analysis.id}", expires_at=analysis.expires_at, csrf_token=csrf)


@router.get("/analyses/{analysis_id}", response_model=AnalysisView)
def get_analysis(analysis_id: UUID, request: Request, response: Response, db: Session = Depends(get_db)):
    analysis, _ = owned_analysis(db, request, analysis_id=analysis_id)
    task = db.get(BackgroundJob, analysis.task_id)
    response.headers["Cache-Control"] = "no-store"
    return AnalysisView(analysis_id=analysis.id, task_id=task.id, status=task.status,
                        expires_at=analysis.expires_at, result=analysis.result, error=task.last_error)


@router.delete("/analyses/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: UUID, request: Request, db: Session = Depends(get_db)):
    analysis, owner = owned_analysis(db, request, analysis_id=analysis_id)
    check_csrf(request, owner)
    remove_analysis(db, analysis)
    db.commit()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
