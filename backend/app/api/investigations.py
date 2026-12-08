"""Bug investigation endpoints."""

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import ServiceContainer, get_container
from app.schemas import InvestigationCreateRequest, InvestigationResponse

router = APIRouter(prefix="/api/investigations", tags=["investigations"])


@router.post("", response_model=InvestigationResponse, status_code=status.HTTP_202_ACCEPTED)
def start_investigation(
    payload: InvestigationCreateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> InvestigationResponse:
    created = container.chat_service.create_investigation(db, payload)
    background_tasks.add_task(container.chat_service.run_investigation_job, created.id)
    return created


@router.get("", response_model=list[InvestigationResponse])
def list_investigations(
    repository_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> list[InvestigationResponse]:
    return container.chat_service.list_investigations(
        db, repository_id=repository_id, limit=limit
    )


@router.get("/{investigation_id}", response_model=InvestigationResponse)
def get_investigation(
    investigation_id: str,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> InvestigationResponse:
    return container.chat_service.get_investigation(db, investigation_id)
