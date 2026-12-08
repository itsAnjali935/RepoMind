"""Repository registration, background indexing, and source explorer endpoints."""

import shutil
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import ServiceContainer, get_container
from app.schemas import (
    IndexedFileDetailResponse,
    IndexedFileSummary,
    IndexTriggerResponse,
    RepositoryCreateRequest,
    RepositoryResponse,
)

router = APIRouter(prefix="/api/repositories", tags=["repositories"])


@router.post("", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
def register_repository(
    payload: RepositoryCreateRequest,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> RepositoryResponse:
    check_remote = container.settings.environment != "test"
    return container.repository_service.register_repository(
        db=db, raw_url=payload.url, check_remote=check_remote
    )


@router.get("", response_model=list[RepositoryResponse])
def list_repositories(
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> list[RepositoryResponse]:
    return container.repository_service.list_repositories(db)


@router.get("/{repo_id}", response_model=RepositoryResponse)
def get_repository(
    repo_id: str,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> RepositoryResponse:
    return container.repository_service.get_repository_response(db, repo_id)


@router.post("/{repo_id}/index", response_model=IndexTriggerResponse, status_code=status.HTTP_202_ACCEPTED)
def trigger_repository_index(
    repo_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> IndexTriggerResponse:
    repo = container.repository_service.get_repository(db, repo_id)
    repo.status = "cloning"
    repo.status_message = "Indexing job queued..."
    db.commit()

    background_tasks.add_task(container.indexing_service.run_indexing_job, repo.id)
    return IndexTriggerResponse(
        repository_id=repo.id,
        status=repo.status,
        message="Repository indexing started in background.",
    )


@router.delete("/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repository(
    repo_id: str,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> None:
    repo = container.repository_service.get_repository(db, repo_id)
    local_path = repo.local_path
    container.bm25_manager.invalidate(repo.id)
    try:
        container.qdrant_store.delete_repository_chunks(repo.id)
    except Exception:
        pass
    db.delete(repo)
    db.commit()
    if local_path:
        path_obj = Path(local_path)
        if path_obj.exists():
            shutil.rmtree(path_obj, ignore_errors=True)


@router.get("/{repo_id}/files", response_model=list[IndexedFileSummary])
def list_repository_files(
    repo_id: str,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> list[IndexedFileSummary]:
    return container.repository_service.list_indexed_files(db, repo_id)


@router.get("/{repo_id}/files/{file_path:path}", response_model=IndexedFileDetailResponse)
def get_repository_file_detail(
    repo_id: str,
    file_path: str,
    db: Session = Depends(get_db),
    container: ServiceContainer = Depends(get_container),
) -> IndexedFileDetailResponse:
    return container.repository_service.get_indexed_file_detail(db, repo_id, file_path)
