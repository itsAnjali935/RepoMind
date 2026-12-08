"""Code-aware BM25 keyword retrieval using rank-bm25."""

import re
import threading
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from app.ingestion.chunker import CodeChunk

_IDENT_RE = re.compile(r"[A-Za-z0-9_./:-]+")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "code", "codebase",
    "do", "does", "for", "from", "how", "if", "in", "implemented", "is", "it",
    "of", "on", "or", "that", "the", "this", "to", "what", "when", "where",
    "which", "who", "why", "with",
}


def tokenize_code(text: str, drop_stopwords: bool = False) -> list[str]:
    """Tokenize code and stack traces while preserving both exact and split sub-identifiers."""
    tokens: list[str] = []
    for raw in _IDENT_RE.findall(text):
        lowered = raw.lower()
        if not (drop_stopwords and lowered in _STOP_WORDS):
            tokens.append(lowered)
        # Also emit split components (snake_case, camelCase, path/dot segments)
        parts = re.split(r"[._/:-]+", raw)
        for part in parts:
            if not part:
                continue
            p_low = part.lower()
            if p_low != lowered and not (drop_stopwords and p_low in _STOP_WORDS):
                tokens.append(p_low)
            camel_parts = _CAMEL_RE.split(part)
            if len(camel_parts) > 1:
                for cp in camel_parts:
                    cp_low = cp.lower()
                    if cp_low and not (drop_stopwords and cp_low in _STOP_WORDS):
                        tokens.append(cp_low)
    return tokens


@dataclass(frozen=True)
class BM25Hit:
    chunk: CodeChunk
    score: float


@dataclass
class _RepoBM25Index:
    commit_sha: str
    chunks: list[CodeChunk]
    bm25: BM25Okapi


class BM25IndexManager:
    """Thread-safe repository-scoped BM25 index manager."""

    def __init__(self) -> None:
        self._indexes: dict[str, _RepoBM25Index] = {}
        self._lock = threading.Lock()

    def build_index(self, repository_id: str, commit_sha: str, chunks: list[CodeChunk]) -> None:
        if not chunks:
            with self._lock:
                self._indexes.pop(repository_id, None)
            return

        corpus = [
            tokenize_code(f"{chunk.file_path} {chunk.symbol_name} {chunk.source_text}")
            for chunk in chunks
        ]
        bm25 = BM25Okapi(corpus)
        with self._lock:
            self._indexes[repository_id] = _RepoBM25Index(
                commit_sha=commit_sha,
                chunks=list(chunks),
                bm25=bm25,
            )

    def invalidate(self, repository_id: str) -> None:
        with self._lock:
            self._indexes.pop(repository_id, None)

    def has_index(self, repository_id: str, commit_sha: str | None = None) -> bool:
        with self._lock:
            entry = self._indexes.get(repository_id)
            if not entry:
                return False
            if commit_sha and entry.commit_sha != commit_sha:
                return False
            return True

    def search(
        self,
        query: str,
        repository_id: str,
        commit_sha: str | None = None,
        top_k: int = 12,
    ) -> list[BM25Hit]:
        with self._lock:
            entry = self._indexes.get(repository_id)
            if not entry:
                return []
            if commit_sha and entry.commit_sha != commit_sha:
                return []

        query_tokens = tokenize_code(query, drop_stopwords=True)
        if not query_tokens:
            query_tokens = tokenize_code(query, drop_stopwords=False)
        if not query_tokens:
            return []

        scores = entry.bm25.get_scores(query_tokens)
        scored_indices = [
            (idx, float(score))
            for idx, score in enumerate(scores)
            if float(score) > 0.0
        ]

        # In very small repositories (e.g. <= 10 chunks), BM25 IDF can be <= 0 when a term
        # appears in >= 50% of chunks; fall back to normalized lexical token overlap.
        if not scored_indices and len(entry.chunks) <= 10:
            query_set = set(query_tokens)
            for idx, chunk in enumerate(entry.chunks):
                doc_tokens = set(
                    tokenize_code(f"{chunk.file_path} {chunk.symbol_name} {chunk.source_text}")
                )
                overlap = len(query_set & doc_tokens)
                if overlap > 0:
                    scored_indices.append((idx, overlap / len(query_set)))

        scored_indices.sort(key=lambda item: item[1], reverse=True)

        return [
            BM25Hit(chunk=entry.chunks[idx], score=score)
            for idx, score in scored_indices[:top_k]
        ]
