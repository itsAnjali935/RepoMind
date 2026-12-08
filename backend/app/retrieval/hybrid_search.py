"""Hybrid retrieval combining dense vector search and BM25 via Reciprocal Rank Fusion (RRF)."""

from dataclasses import dataclass, field

from app.exceptions import DependencyUnavailableError
from app.ingestion.chunker import CodeChunk
from app.retrieval.embeddings import EmbeddingProvider
from app.retrieval.keyword_search import BM25Hit, BM25IndexManager
from app.retrieval.qdrant_store import DenseHit, QdrantStore
from app.schemas import RetrievedEvidence


@dataclass
class HybridSearchResult:
    results: list[RetrievedEvidence]
    dense_used: bool
    bm25_used: bool
    warnings: list[str] = field(default_factory=list)


def _overlap_ratio(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    inter_start = max(a_start, b_start)
    inter_end = min(a_end, b_end)
    if inter_end < inter_start:
        return 0.0
    inter_len = inter_end - inter_start + 1
    min_len = min(a_end - a_start + 1, b_end - b_start + 1)
    if min_len <= 0:
        return 0.0
    return inter_len / min_len


def fuse_and_deduplicate(
    dense_hits: list[DenseHit],
    bm25_hits: list[BM25Hit],
    rrf_k: int = 60,
    top_k: int = 8,
    overlap_threshold: float = 0.65,
) -> list[RetrievedEvidence]:
    """Merge dense and BM25 ranked lists using Reciprocal Rank Fusion and deduplicate overlaps."""
    fused: dict[str, dict] = {}

    for rank, hit in enumerate(dense_hits, start=1):
        entry = fused.setdefault(
            hit.chunk_id,
            {
                "chunk_id": hit.chunk_id,
                "file_path": hit.file_path,
                "symbol_name": hit.symbol_name,
                "symbol_type": hit.symbol_type,
                "start_line": hit.start_line,
                "end_line": hit.end_line,
                "source_text": hit.source_text,
                "dense_score": None,
                "bm25_score": None,
                "rrf_score": 0.0,
                "sources": set(),
            },
        )
        entry["dense_score"] = hit.score
        entry["rrf_score"] += 1.0 / (rrf_k + rank)
        entry["sources"].add("dense")

    for rank, hit in enumerate(bm25_hits, start=1):
        c: CodeChunk = hit.chunk
        entry = fused.setdefault(
            c.chunk_id,
            {
                "chunk_id": c.chunk_id,
                "file_path": c.file_path,
                "symbol_name": c.symbol_name,
                "symbol_type": c.symbol_type,
                "start_line": c.start_line,
                "end_line": c.end_line,
                "source_text": c.source_text,
                "dense_score": None,
                "bm25_score": None,
                "rrf_score": 0.0,
                "sources": set(),
            },
        )
        entry["bm25_score"] = hit.score
        entry["rrf_score"] += 1.0 / (rrf_k + rank)
        entry["sources"].add("bm25")

    ranked = sorted(fused.values(), key=lambda item: item["rrf_score"], reverse=True)

    deduplicated: list[RetrievedEvidence] = []
    for item in ranked:
        overlaps = any(
            existing.file_path == item["file_path"]
            and _overlap_ratio(
                existing.start_line,
                existing.end_line,
                item["start_line"],
                item["end_line"],
            )
            >= overlap_threshold
            for existing in deduplicated
        )
        if overlaps:
            continue

        sources = item["sources"]
        if len(sources) == 2:
            source_label = "hybrid"
        elif "dense" in sources:
            source_label = "dense"
        else:
            source_label = "bm25"

        deduplicated.append(
            RetrievedEvidence(
                chunk_id=item["chunk_id"],
                file_path=item["file_path"],
                symbol_name=item["symbol_name"],
                symbol_type=item["symbol_type"],
                start_line=item["start_line"],
                end_line=item["end_line"],
                source_text=item["source_text"],
                dense_score=item["dense_score"],
                bm25_score=item["bm25_score"],
                rrf_score=round(item["rrf_score"], 6),
                retrieval_source=source_label,
            )
        )
        if len(deduplicated) >= top_k:
            break

    return deduplicated


class HybridRetriever:
    """Coordinates dense Qdrant search and BM25 keyword search with graceful degradation."""

    def __init__(
        self,
        qdrant_store: QdrantStore,
        embedding_provider: EmbeddingProvider,
        bm25_manager: BM25IndexManager,
    ) -> None:
        self.qdrant_store = qdrant_store
        self.embedding_provider = embedding_provider
        self.bm25_manager = bm25_manager

    def retrieve(
        self,
        query: str,
        repository_id: str,
        commit_sha: str | None = None,
        top_k: int = 8,
        dense_top_k: int = 12,
        bm25_top_k: int = 12,
        rrf_k: int = 60,
    ) -> HybridSearchResult:
        warnings: list[str] = []
        dense_hits: list[DenseHit] = []
        dense_used = False

        try:
            query_vector = self.embedding_provider.embed_query(query)
            dense_hits = self.qdrant_store.search(
                query_vector=query_vector,
                repository_id=repository_id,
                commit_sha=commit_sha,
                top_k=dense_top_k,
            )
            dense_used = True
        except DependencyUnavailableError as exc:
            warnings.append(f"Dense retrieval unavailable, using BM25 fallback: {exc.message}")

        bm25_hits = self.bm25_manager.search(
            query=query,
            repository_id=repository_id,
            commit_sha=commit_sha,
            top_k=bm25_top_k,
        )
        bm25_used = self.bm25_manager.has_index(repository_id, commit_sha=commit_sha)

        results = fuse_and_deduplicate(
            dense_hits=dense_hits,
            bm25_hits=bm25_hits,
            rrf_k=rrf_k,
            top_k=top_k,
        )
        return HybridSearchResult(
            results=results,
            dense_used=dense_used,
            bm25_used=bm25_used,
            warnings=warnings,
        )
