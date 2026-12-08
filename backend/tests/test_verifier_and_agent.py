"""Unit tests for deterministic citation verification and LangGraph agent workflow."""

import json
from pathlib import Path

from app.agent.graph import build_investigation_graph
from app.agent.nodes import AgentDependencies, RepoFileSnapshot
from app.agent.verifier import verify_citations_against_files
from app.config import Settings
from app.exceptions import DependencyUnavailableError
from app.ingestion.chunker import CodeChunk
from app.retrieval.hybrid_search import HybridRetriever
from app.retrieval.keyword_search import BM25IndexManager
from tests.conftest import FakeEmbeddingProvider, FakeLLMProvider, InMemoryQdrantStore


def test_verifier_rejects_fabricated_files_and_out_of_range_lines() -> None:
    files = {
        "app/auth.py": [
            "def verify_token(token: str) -> bool:",
            "    return bool(token)",
        ]
    }
    proposed = [
        {
            "file_path": "app/auth.py",
            "start_line": 1,
            "end_line": 2,
            "snippet": "def verify_token(token: str) -> bool:",
            "claim": "Validates token",
        },
        {
            "file_path": "app/ghost_file.py",
            "start_line": 1,
            "end_line": 5,
            "snippet": "def ghost(): pass",
            "claim": "Hallucinated file",
        },
        {
            "file_path": "app/auth.py",
            "start_line": 10,
            "end_line": 20,
            "snippet": "nonexistent",
            "claim": "Out of bounds line range",
        },
    ]

    report = verify_citations_against_files(proposed, files, retrieved_chunks_count=1)
    assert len(report.valid_citations) == 1
    assert len(report.rejected_citations) == 2
    assert report.evidence_label == "partial_evidence"
    assert report.uncertainty_notice is not None


def test_langgraph_agent_retries_at_most_twice_and_handles_insufficient_evidence(tmp_path: Path) -> None:
    chunk = CodeChunk(
        chunk_id="c1",
        repository_id="r1",
        repository_url="https://github.com/o/r",
        commit_sha="sha1",
        file_path="app/auth.py",
        language="python",
        symbol_name="verify_token",
        symbol_type="function",
        start_line=1,
        end_line=3,
        source_text="def verify_token(token):\n    return token == 'ok'\n",
    )
    emb = FakeEmbeddingProvider()
    qdrant = InMemoryQdrantStore()
    qdrant.upsert_chunks([chunk], emb.embed_texts([chunk.source_text]))
    bm25 = BM25IndexManager()
    bm25.build_index("r1", "sha1", [chunk])
    retriever = HybridRetriever(qdrant, emb, bm25)  # type: ignore[arg-type]

    # LLM cites a non-existent file first -> triggers retry, max 2 attempts -> ends cleanly
    llm = FakeLLMProvider(
        response_factory=lambda _p: json.dumps(
            {
                "answer": "Could not find billing logic.",
                "citations": [
                    {
                        "file_path": "app/missing.py",
                        "start_line": 1,
                        "end_line": 3,
                        "snippet": "missing",
                        "claim": "Invalid",
                    }
                ],
                "insufficient_evidence": True,
                "uncertainty_reason": "No billing module found in repository.",
            }
        )
    )

    deps = AgentDependencies(
        retriever=retriever,
        llm_provider=llm,
        settings=Settings(environment="test", agent_max_retrieval_attempts=2),
        load_repo_snapshot=lambda _rid: RepoFileSnapshot(
            repo_root=None,
            indexed_files={
                "app/auth.py": {
                    "imports": [],
                    "calls": [],
                    "symbols": [],
                    "line_count": 3,
                }
            },
        ),
    )
    graph = build_investigation_graph(deps)
    result = graph.invoke(
        {
            "repository_id": "r1",
            "commit_sha": "sha1",
            "user_query": "Where is billing_invoice_pdf implemented?",
            "retry_count": 0,
            "investigation_steps": [],
        }
    )

    assert result["retry_count"] == 2
    assert result["evidence_label"] == "insufficient_evidence"
    assert len(result["evidence"]) == 0
    assert len(result["rejected_citations"]) == 1


def test_langgraph_agent_handles_offline_ollama_gracefully() -> None:
    chunk = CodeChunk(
        chunk_id="c1",
        repository_id="r1",
        repository_url="https://github.com/o/r",
        commit_sha="sha1",
        file_path="app/auth.py",
        language="python",
        symbol_name="verify_token",
        symbol_type="function",
        start_line=1,
        end_line=2,
        source_text="def verify_token(token):\n    return bool(token)",
    )
    emb = FakeEmbeddingProvider()
    qdrant = InMemoryQdrantStore()
    qdrant.upsert_chunks([chunk], emb.embed_texts([chunk.source_text]))
    bm25 = BM25IndexManager()
    bm25.build_index("r1", "sha1", [chunk])
    retriever = HybridRetriever(qdrant, emb, bm25)  # type: ignore[arg-type]

    class OfflineLLM(FakeLLMProvider):
        def generate(self, system_prompt: str, user_prompt: str, format_json: bool = False) -> str:
            raise DependencyUnavailableError("Ollama is offline.")

    deps = AgentDependencies(
        retriever=retriever,
        llm_provider=OfflineLLM(),
        settings=Settings(environment="test"),
        load_repo_snapshot=lambda _rid: RepoFileSnapshot(
            repo_root=None,
            indexed_files={"app/auth.py": {"imports": [], "calls": [], "symbols": [], "line_count": 2}},
        ),
    )
    graph = build_investigation_graph(deps)
    result = graph.invoke(
        {
            "repository_id": "r1",
            "commit_sha": "sha1",
            "user_query": "How does verify_token work?",
            "retry_count": 0,
            "investigation_steps": [],
        }
    )

    assert result["llm_available"] is False
    assert "Ollama is offline" in result["final_answer"]
    assert result["retry_count"] == 1
