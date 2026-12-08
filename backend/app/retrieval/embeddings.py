"""Embedding provider wrapping SentenceTransformers BAAI/bge-small-en-v1.5."""

import threading
from abc import ABC, abstractmethod

from app.exceptions import DependencyUnavailableError
from app.schemas import DependencyStatus


class EmbeddingProvider(ABC):
    """Abstract embedding interface for indexing and query encoding."""

    model_name: str
    dimension: int

    @abstractmethod
    def embed_texts(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        """Encode document chunks into dense vectors."""

    @abstractmethod
    def embed_query(self, query: str) -> list[float]:
        """Encode a search query into a dense vector."""

    @abstractmethod
    def health_check(self) -> DependencyStatus:
        """Report readiness without raising."""


class SentenceTransformerEmbeddingProvider(EmbeddingProvider):
    """Lazy-loaded SentenceTransformer provider for BAAI/bge-small-en-v1.5 (384-d)."""

    # BGE v1.5 recommends a short query instruction prefix for retrieval queries
    _BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5", dimension: int = 384) -> None:
        self.model_name = model_name
        self.dimension = dimension
        self._model = None
        self._load_error: str | None = None
        self._lock = threading.Lock()

    def _get_model(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(self.model_name)
                self._load_error = None
                return self._model
            except Exception as exc:  # pragma: no cover - environment dependent
                self._load_error = str(exc)
                raise DependencyUnavailableError(
                    f"Embedding model '{self.model_name}' could not be loaded: {exc}"
                ) from exc

    def embed_texts(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [vec.tolist() for vec in vectors]

    def embed_query(self, query: str) -> list[float]:
        model = self._get_model()
        prompt_text = (
            f"{self._BGE_QUERY_PREFIX}{query}"
            if "bge-" in self.model_name.lower()
            else query
        )
        vector = model.encode(
            prompt_text,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return vector.tolist()

    def health_check(self) -> DependencyStatus:
        if self._model is not None:
            return DependencyStatus(
                name="embeddings",
                status="connected",
                detail=f"Loaded {self.model_name} ({self.dimension}-d).",
                metadata={"model": self.model_name, "dimension": self.dimension, "loaded": True},
            )
        if self._load_error:
            return DependencyStatus(
                name="embeddings",
                status="unavailable",
                detail=f"Failed to load {self.model_name}: {self._load_error}",
                setup_hint="Ensure sentence-transformers is installed and HuggingFace model cache is accessible.",
                metadata={"model": self.model_name, "dimension": self.dimension, "loaded": False},
            )
        return DependencyStatus(
            name="embeddings",
            status="connected",
            detail=f"Configured {self.model_name} ({self.dimension}-d, lazy-loaded on first use).",
            metadata={"model": self.model_name, "dimension": self.dimension, "loaded": False},
        )
