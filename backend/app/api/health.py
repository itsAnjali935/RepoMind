"""Health and dependency connectivity endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import ServiceContainer, get_container
from app.schemas import DependenciesHealthResponse, HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> HealthResponse:
    db_status = "connected"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "unavailable"

    qdrant_dep = container.qdrant_store.health_check()
    ollama_dep = container.llm_provider.health_check()

    overall = (
        "ok"
        if db_status == "connected"
        and qdrant_dep.status == "connected"
        and ollama_dep.status == "connected"
        else "degraded"
    )
    return HealthResponse(
        status=overall,
        app_name=container.settings.app_name,
        version=container.settings.app_version,
        database_status=db_status,  # type: ignore[arg-type]
        qdrant_status=qdrant_dep.status,  # type: ignore[arg-type]
        ollama_status=ollama_dep.status,
    )


@router.get("/health/dependencies", response_model=DependenciesHealthResponse)
def dependencies_health(
    container: ServiceContainer = Depends(get_container),
) -> DependenciesHealthResponse:
    qdrant_dep = container.qdrant_store.health_check()
    ollama_dep = container.llm_provider.health_check()
    emb_dep = container.embedding_provider.health_check()

    overall = (
        "ok"
        if qdrant_dep.status == "connected"
        and ollama_dep.status == "connected"
        and emb_dep.status == "connected"
        else "degraded"
    )
    return DependenciesHealthResponse(
        overall_status=overall,
        qdrant=qdrant_dep,
        ollama=ollama_dep,
        embeddings=emb_dep,
    )
