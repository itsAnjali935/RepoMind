"""Shared test fixtures with isolated SQLite DB, in-memory fakes for Qdrant/Embeddings/LLM."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.database import create_db_engine, init_db
from app.dependencies import ServiceContainer, get_container
from app.evaluation.runner import EvaluationService
from app.ingestion.chunker import CodeChunk
from app.main import create_app
from app.models import Repository
from app.retrieval.embeddings import EmbeddingProvider
from app.retrieval.hybrid_search import HybridRetriever
from app.retrieval.keyword_search import BM25IndexManager
from app.retrieval.qdrant_store import DenseHit
from app.schemas import DependencyStatus
from app.services.chat_service import ChatAndInvestigationService
from app.services.indexing_service import IndexingService
from app.services.llm_provider import LLMProvider
from app.services.repository_service import RepositoryService


class FakeEmbeddingProvider(EmbeddingProvider):
    model_name = "fake-bge-small"
    dimension = 8

    def _vec(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        vals = [(b - 127.5) / 127.5 for b in digest[: self.dimension]]
        norm = sum(v * v for v in vals) ** 0.5 or 1.0
        return [v / norm for v in vals]

    def embed_texts(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._vec(query)

    def health_check(self) -> DependencyStatus:
        return DependencyStatus(name="embeddings", status="connected", detail="Fake embeddings ready.")


class InMemoryQdrantStore:
    """In-memory Qdrant double preserving repository_id and commit_sha isolation."""

    def __init__(self) -> None:
        self.points: list[tuple[CodeChunk, list[float]]] = []

    def health_check(self) -> DependencyStatus:
        return DependencyStatus(name="qdrant", status="connected", detail="In-memory test Qdrant.")

    def delete_repository_chunks(self, repository_id: str) -> None:
        self.points = [(c, v) for c, v in self.points if c.repository_id != repository_id]

    def upsert_chunks(self, chunks: list[CodeChunk], vectors: list[list[float]], batch_size: int = 100) -> int:
        for c, v in zip(chunks, vectors, strict=True):
            self.points.append((c, v))
        return len(chunks)

    def search(
        self,
        query_vector: list[float],
        repository_id: str,
        commit_sha: str | None = None,
        top_k: int = 12,
    ) -> list[DenseHit]:
        scored: list[DenseHit] = []
        for c, v in self.points:
            if c.repository_id != repository_id:
                continue
            if commit_sha and c.commit_sha != commit_sha:
                continue
            score = sum(a * b for a, b in zip(query_vector, v, strict=True))
            scored.append(
                DenseHit(
                    chunk_id=c.chunk_id,
                    file_path=c.file_path,
                    symbol_name=c.symbol_name,
                    symbol_type=c.symbol_type,
                    start_line=c.start_line,
                    end_line=c.end_line,
                    source_text=c.source_text,
                    score=float(score),
                )
            )
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:top_k]


class FakeLLMProvider(LLMProvider):
    model_name = "fake-qwen2.5-coder:3b"

    def __init__(self, response_factory=None) -> None:
        self.response_factory = response_factory
        self.calls: list[dict[str, Any]] = []

    def health_check(self) -> DependencyStatus:
        return DependencyStatus(name="ollama", status="connected", detail="Fake Ollama ready.")

    def generate(self, system_prompt: str, user_prompt: str, format_json: bool = False) -> str:
        self.calls.append({"system_prompt": system_prompt, "user_prompt": user_prompt})
        if self.response_factory:
            return self.response_factory(user_prompt)
        return json.dumps(
            {
                "answer": "Authentication is verified in `auth.py` lines 1-10.",
                "root_cause_summary": "Token expiration mismatch in verify_token.",
                "confirmed_findings": ["verify_token checks exp claim"],
                "hypotheses": [
                    {
                        "title": "Clock skew or missing secret",
                        "explanation": "Token verification fails when secret is None.",
                        "status": "inferred_hypothesis",
                        "supporting_files": ["app/auth.py"],
                    }
                ],
                "diagnostic_steps": ["Log incoming token claims before decode."],
                "citations": [],
                "insufficient_evidence": False,
                "uncertainty_reason": None,
            }
        )


@pytest.fixture()
def sample_repo_dir(tmp_path: Path) -> Path:
    repo_dir = tmp_path / "sample_repo"
    (repo_dir / "app").mkdir(parents=True)
    (repo_dir / "app" / "__init__.py").write_text('"""Sample package."""\n', encoding="utf-8")
    (repo_dir / "app" / "auth.py").write_text(
        '''"""Authentication helpers."""


def verify_token(token: str, secret: str) -> bool:
    """Validate bearer token signature."""
    if not token or not secret:
        raise ValueError("Missing token or secret")
    return token.startswith(secret)


def authenticate_request(header: str, secret: str) -> bool:
    token = header.replace("Bearer ", "").strip()
    return verify_token(token, secret)
''',
        encoding="utf-8",
    )
    (repo_dir / "app" / "orders.py").write_text(
        '''"""Order processing module."""

from app.auth import authenticate_request


class OrderService:
    def submit_order(self, auth_header: str, amount: float) -> dict:
        if not authenticate_request(auth_header, "sec"):
            raise PermissionError("Unauthorized order submission")
        if amount <= 0:
            raise ValueError("Order amount must be positive")
        return {"status": "accepted", "amount": amount}
''',
        encoding="utf-8",
    )
    return repo_dir


@pytest.fixture()
def test_context(tmp_path: Path):
    db_path = tmp_path / "test_repomind.db"
    settings = Settings(
        environment="test",
        database_url=f"sqlite:///{db_path.as_posix()}",
        repos_workspace_dir=tmp_path / "repos",
    )
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    SessionTesting = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    fake_emb = FakeEmbeddingProvider()
    fake_qdrant = InMemoryQdrantStore()
    bm25 = BM25IndexManager()
    retriever = HybridRetriever(
        qdrant_store=fake_qdrant,  # type: ignore[arg-type]
        embedding_provider=fake_emb,
        bm25_manager=bm25,
    )
    fake_llm = FakeLLMProvider()
    repo_service = RepositoryService()
    indexing_service = IndexingService(
        settings=settings,
        session_factory=SessionTesting,
        embedding_provider=fake_emb,
        qdrant_store=fake_qdrant,  # type: ignore[arg-type]
        bm25_manager=bm25,
    )
    chat_service = ChatAndInvestigationService(
        settings=settings,
        session_factory=SessionTesting,
        retriever=retriever,
        llm_provider=fake_llm,
        indexing_service=indexing_service,
    )
    eval_service = EvaluationService(
        settings=settings,
        session_factory=SessionTesting,
        retriever=retriever,
        indexing_service=indexing_service,
        chat_service=chat_service,
    )

    container = ServiceContainer.__new__(ServiceContainer)
    container.settings = settings
    container.embedding_provider = fake_emb
    container.qdrant_store = fake_qdrant  # type: ignore[assignment]
    container.bm25_manager = bm25
    container.hybrid_retriever = retriever
    container.llm_provider = fake_llm
    container.repository_service = repo_service
    container.indexing_service = indexing_service
    container.chat_service = chat_service
    container.evaluation_service = eval_service

    app = create_app()

    def override_get_db():
        db = SessionTesting()
        try:
            yield db
        finally:
            db.close()

    from app.database import get_db

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_container] = lambda: container

    client = TestClient(app)
    return {
        "client": client,
        "container": container,
        "session_factory": SessionTesting,
        "settings": settings,
        "fake_llm": fake_llm,
        "fake_qdrant": fake_qdrant,
        "Repository": Repository,
    }
