"""Unit tests for BM25 tokenization, RRF fusion, deduplication, and repo isolation."""

from app.ingestion.chunker import CodeChunk
from app.retrieval.hybrid_search import HybridRetriever, fuse_and_deduplicate
from app.retrieval.keyword_search import BM25IndexManager, tokenize_code
from app.retrieval.qdrant_store import DenseHit
from tests.conftest import FakeEmbeddingProvider, InMemoryQdrantStore


def _chunk(cid: str, repo_id: str, file_path: str, symbol: str, start: int, end: int, text: str) -> CodeChunk:
    return CodeChunk(
        chunk_id=cid,
        repository_id=repo_id,
        repository_url="https://github.com/o/r",
        commit_sha="sha1",
        file_path=file_path,
        language="python",
        symbol_name=symbol,
        symbol_type="function",
        start_line=start,
        end_line=end,
        source_text=text,
    )


def test_code_tokenizer_splits_snake_and_camel_case() -> None:
    tokens = tokenize_code("verifyJwtToken app/auth_service.py")
    assert "verifyjwttoken" in tokens
    assert "verify" in tokens
    assert "jwt" in tokens
    assert "token" in tokens
    assert "auth" in tokens


def test_rrf_fusion_and_overlap_deduplication() -> None:
    c1 = _chunk("c1", "r1", "app/auth.py", "verify_token", 10, 20, "def verify_token(): pass")
    c2 = _chunk("c2", "r1", "app/auth.py", "verify_token_part", 11, 20, "def verify_token(): pass")
    c3 = _chunk("c3", "r1", "app/orders.py", "submit_order", 1, 15, "def submit_order(): pass")

    bm25 = BM25IndexManager()
    bm25.build_index("r1", "sha1", [c1, c2, c3])

    dense_hits = [
        DenseHit("c1", "app/auth.py", "verify_token", "function", 10, 20, c1.source_text, 0.91),
        DenseHit("c2", "app/auth.py", "verify_token_part", "function", 11, 20, c2.source_text, 0.89),
    ]
    bm25_hits = bm25.search("verify_token", "r1", "sha1", top_k=5)

    fused = fuse_and_deduplicate(dense_hits, bm25_hits, rrf_k=60, top_k=5)
    # c2 overlaps c1 heavily in app/auth.py (lines 11-20 vs 10-20) and must be deduplicated
    ids = [r.chunk_id for r in fused]
    assert "c1" in ids
    assert "c2" not in ids
    assert fused[0].retrieval_source == "hybrid"


def test_hybrid_retriever_filters_by_repository_id() -> None:
    c_repo1 = _chunk("c1", "repo_1", "a.py", "login_user", 1, 5, "def login_user(): return True")
    c_repo2 = _chunk("c2", "repo_2", "b.py", "login_user", 1, 5, "def login_user(): return False")

    emb = FakeEmbeddingProvider()
    qdrant = InMemoryQdrantStore()
    qdrant.upsert_chunks([c_repo1, c_repo2], emb.embed_texts([c_repo1.source_text, c_repo2.source_text]))

    bm25 = BM25IndexManager()
    bm25.build_index("repo_1", "sha1", [c_repo1])
    bm25.build_index("repo_2", "sha1", [c_repo2])

    retriever = HybridRetriever(qdrant, emb, bm25)  # type: ignore[arg-type]
    res = retriever.retrieve("login_user", repository_id="repo_1", commit_sha="sha1", top_k=5)

    assert len(res.results) == 1
    assert res.results[0].file_path == "a.py"
