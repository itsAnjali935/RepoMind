"""FastAPI dependency container for shared singletons and runtime configuration."""

from functools import lru_cache

from app.config import Settings, get_settings
from app.database import SessionLocal
from app.evaluation.runner import EvaluationService
from app.retrieval.embeddings import SentenceTransformerEmbeddingProvider
from app.retrieval.hybrid_search import HybridRetriever
from app.retrieval.keyword_search import BM25IndexManager
from app.retrieval.qdrant_store import QdrantStore
from app.services.chat_service import ChatAndInvestigationService
from app.services.indexing_service import IndexingService
from app.services.llm_provider import OllamaProvider
from app.services.repository_service import RepositoryService


class ServiceContainer:
    """Holds application-wide singletons configured from Settings."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.embedding_provider = SentenceTransformerEmbeddingProvider(
            model_name=settings.embedding_model,
            dimension=settings.embedding_dimension,
        )
        self.qdrant_store = QdrantStore(
            url=settings.qdrant_url,
            collection_name=settings.qdrant_collection_name,
            embedding_dimension=settings.embedding_dimension,
            timeout_seconds=settings.qdrant_timeout_seconds,
        )
        self.bm25_manager = BM25IndexManager()
        self.hybrid_retriever = HybridRetriever(
            qdrant_store=self.qdrant_store,
            embedding_provider=self.embedding_provider,
            bm25_manager=self.bm25_manager,
        )
        self.llm_provider = OllamaProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.ollama_model,
            timeout_seconds=settings.ollama_timeout_seconds,
            temperature=settings.ollama_temperature,
        )
        self.repository_service = RepositoryService()
        self.indexing_service = IndexingService(
            settings=settings,
            session_factory=SessionLocal,
            embedding_provider=self.embedding_provider,
            qdrant_store=self.qdrant_store,
            bm25_manager=self.bm25_manager,
        )
        self.chat_service = ChatAndInvestigationService(
            settings=settings,
            session_factory=SessionLocal,
            retriever=self.hybrid_retriever,
            llm_provider=self.llm_provider,
            indexing_service=self.indexing_service,
        )
        self.evaluation_service = EvaluationService(
            settings=settings,
            session_factory=SessionLocal,
            retriever=self.hybrid_retriever,
            indexing_service=self.indexing_service,
            chat_service=self.chat_service,
        )


@lru_cache
def get_container() -> ServiceContainer:
    return ServiceContainer(get_settings())
