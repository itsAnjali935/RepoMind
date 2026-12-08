"""Runtime settings inspection and update endpoints."""

from fastapi import APIRouter, Depends

from app.dependencies import ServiceContainer, get_container
from app.schemas import RuntimeSettingsResponse, RuntimeSettingsUpdateRequest

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=RuntimeSettingsResponse)
def get_runtime_settings(
    container: ServiceContainer = Depends(get_container),
) -> RuntimeSettingsResponse:
    s = container.settings
    return RuntimeSettingsResponse(
        ollama_base_url=s.ollama_base_url,
        ollama_model=container.llm_provider.model_name,
        embedding_model=s.embedding_model,
        embedding_dimension=s.embedding_dimension,
        qdrant_url=s.qdrant_url,
        qdrant_collection_name=s.qdrant_collection_name,
        retrieval_top_k=s.retrieval_top_k,
        dense_top_k=s.dense_top_k,
        bm25_top_k=s.bm25_top_k,
        rrf_k=s.rrf_k,
        max_repo_size_mb=s.max_repo_size_mb,
        max_files_per_repo=s.max_files_per_repo,
        max_file_size_bytes=s.max_file_size_bytes,
        agent_max_retrieval_attempts=s.agent_max_retrieval_attempts,
    )


@router.patch("", response_model=RuntimeSettingsResponse)
def update_runtime_settings(
    payload: RuntimeSettingsUpdateRequest,
    container: ServiceContainer = Depends(get_container),
) -> RuntimeSettingsResponse:
    s = container.settings
    if payload.retrieval_top_k is not None:
        s.retrieval_top_k = payload.retrieval_top_k
    if payload.dense_top_k is not None:
        s.dense_top_k = payload.dense_top_k
    if payload.bm25_top_k is not None:
        s.bm25_top_k = payload.bm25_top_k
    if payload.rrf_k is not None:
        s.rrf_k = payload.rrf_k
    if payload.ollama_model is not None:
        s.ollama_model = payload.ollama_model.strip()
        container.llm_provider.model_name = s.ollama_model
    return get_runtime_settings(container)
