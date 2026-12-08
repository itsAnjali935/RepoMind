"""Qdrant vector database adapter with resilient connectivity and repository-scoped filtering."""

import uuid
from dataclasses import dataclass
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels

from app.exceptions import DependencyUnavailableError
from app.ingestion.chunker import CodeChunk
from app.schemas import DependencyStatus


@dataclass(frozen=True)
class DenseHit:
    chunk_id: str
    file_path: str
    symbol_name: str
    symbol_type: str
    start_line: int
    end_line: int
    source_text: str
    score: float


def _point_uuid(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"repomind:{chunk_id}"))


class QdrantStore:
    """Qdrant vector store adapter for code chunks."""

    def __init__(
        self,
        url: str,
        collection_name: str = "repomind_chunks",
        embedding_dimension: int = 384,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.url = url
        self.collection_name = collection_name
        self.embedding_dimension = embedding_dimension
        self.timeout_seconds = timeout_seconds
        self._client: QdrantClient | None = None

    def _get_client(self) -> QdrantClient:
        if self._client is None:
            self._client = QdrantClient(url=self.url, timeout=self.timeout_seconds)
        return self._client

    def health_check(self) -> DependencyStatus:
        try:
            client = self._get_client()
            collections = client.get_collections()
            names = [c.name for c in collections.collections]
            has_collection = self.collection_name in names
            return DependencyStatus(
                name="qdrant",
                status="connected",
                detail=(
                    f"Connected to Qdrant at {self.url}. Collection '{self.collection_name}' "
                    f"{'ready' if has_collection else 'will be created on first index'}."
                ),
                metadata={
                    "url": self.url,
                    "collection": self.collection_name,
                    "collection_exists": has_collection,
                    "dimension": self.embedding_dimension,
                    "distance": "Cosine",
                },
            )
        except Exception as exc:
            return DependencyStatus(
                name="qdrant",
                status="unavailable",
                detail=f"Cannot reach Qdrant at {self.url}: {exc}",
                setup_hint="Start Qdrant locally with `docker compose up -d qdrant`.",
                metadata={"url": self.url, "collection": self.collection_name},
            )

    def ensure_collection(self) -> None:
        try:
            client = self._get_client()
            if not client.collection_exists(self.collection_name):
                client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=qmodels.VectorParams(
                        size=self.embedding_dimension,
                        distance=qmodels.Distance.COSINE,
                    ),
                )
                client.create_payload_index(
                    collection_name=self.collection_name,
                    field_name="repository_id",
                    field_schema=qmodels.PayloadSchemaType.KEYWORD,
                )
                client.create_payload_index(
                    collection_name=self.collection_name,
                    field_name="commit_sha",
                    field_schema=qmodels.PayloadSchemaType.KEYWORD,
                )
        except Exception as exc:
            raise DependencyUnavailableError(
                f"Qdrant unavailable while ensuring collection '{self.collection_name}': {exc}"
            ) from exc

    def delete_repository_chunks(self, repository_id: str) -> None:
        """Delete all indexed points belonging to a repository before re-indexing."""
        try:
            client = self._get_client()
            if not client.collection_exists(self.collection_name):
                return
            client.delete(
                collection_name=self.collection_name,
                points_selector=qmodels.FilterSelector(
                    filter=qmodels.Filter(
                        must=[
                            qmodels.FieldCondition(
                                key="repository_id",
                                match=qmodels.MatchValue(value=repository_id),
                            )
                        ]
                    )
                ),
                wait=True,
            )
        except Exception as exc:
            raise DependencyUnavailableError(
                f"Qdrant failed to delete old chunks for repository '{repository_id}': {exc}"
            ) from exc

    def upsert_chunks(
        self,
        chunks: list[CodeChunk],
        vectors: list[list[float]],
        batch_size: int = 100,
    ) -> int:
        if len(chunks) != len(vectors):
            raise ValueError("Chunks and vectors length mismatch.")
        if not chunks:
            return 0

        self.ensure_collection()
        client = self._get_client()

        points: list[qmodels.PointStruct] = []
        for chunk, vec in zip(chunks, vectors, strict=True):
            payload: dict[str, Any] = {
                "chunk_id": chunk.chunk_id,
                "repository_id": chunk.repository_id,
                "repository_url": chunk.repository_url,
                "commit_sha": chunk.commit_sha,
                "file_path": chunk.file_path,
                "language": chunk.language,
                "symbol_name": chunk.symbol_name,
                "symbol_type": chunk.symbol_type,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "source_text": chunk.source_text,
            }
            points.append(
                qmodels.PointStruct(
                    id=_point_uuid(chunk.chunk_id),
                    vector=vec,
                    payload=payload,
                )
            )

        try:
            for start in range(0, len(points), batch_size):
                batch = points[start : start + batch_size]
                client.upsert(collection_name=self.collection_name, points=batch, wait=True)
            return len(points)
        except Exception as exc:
            raise DependencyUnavailableError(f"Qdrant upsert failed: {exc}") from exc

    def search(
        self,
        query_vector: list[float],
        repository_id: str,
        commit_sha: str | None = None,
        top_k: int = 12,
    ) -> list[DenseHit]:
        try:
            client = self._get_client()
            if not client.collection_exists(self.collection_name):
                return []

            must_conditions = [
                qmodels.FieldCondition(
                    key="repository_id",
                    match=qmodels.MatchValue(value=repository_id),
                )
            ]
            if commit_sha:
                must_conditions.append(
                    qmodels.FieldCondition(
                        key="commit_sha",
                        match=qmodels.MatchValue(value=commit_sha),
                    )
                )

            query_filter = qmodels.Filter(must=must_conditions)
            response = client.query_points(
                collection_name=self.collection_name,
                query=query_vector,
                query_filter=query_filter,
                limit=top_k,
                with_payload=True,
            )

            hits: list[DenseHit] = []
            for point in response.points:
                payload = point.payload or {}
                hits.append(
                    DenseHit(
                        chunk_id=str(payload.get("chunk_id", point.id)),
                        file_path=str(payload.get("file_path", "")),
                        symbol_name=str(payload.get("symbol_name", "")),
                        symbol_type=str(payload.get("symbol_type", "module")),
                        start_line=int(payload.get("start_line", 1)),
                        end_line=int(payload.get("end_line", 1)),
                        source_text=str(payload.get("source_text", "")),
                        score=float(point.score),
                    )
                )
            return hits
        except Exception as exc:
            raise DependencyUnavailableError(f"Qdrant search failed: {exc}") from exc
