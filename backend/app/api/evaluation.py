"""Evaluation benchmark endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import ServiceContainer, get_container
from app.schemas import EvaluationRunRequest, EvaluationRunResponse

router = APIRouter(prefix="/api/evaluation", tags=["evaluation"])


@router.post("/run", response_model=EvaluationRunResponse)
def run_evaluation(
    payload: EvaluationRunRequest,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> EvaluationRunResponse:
    return container.evaluation_service.run_evaluation(db, payload)


@router.get("/results", response_model=list[EvaluationRunResponse])
def get_evaluation_results(
    repository_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> list[EvaluationRunResponse]:
    return container.evaluation_service.list_results(
        db, repository_id=repository_id, limit=limit
    )
