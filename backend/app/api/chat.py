"""Codebase Q&A endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import ServiceContainer, get_container
from app.schemas import ChatRequest, ChatResponse, QueryHistoryItem

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def ask_codebase(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> ChatResponse:
    return container.chat_service.ask_codebase(db, payload)


@router.get("/history", response_model=list[QueryHistoryItem])
def get_query_history(
    repository_id: str | None = Query(default=None),
    limit: int = Query(default=15, ge=1, le=50),
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> list[QueryHistoryItem]:
    return container.chat_service.list_recent_queries(db, repository_id=repository_id, limit=limit)
