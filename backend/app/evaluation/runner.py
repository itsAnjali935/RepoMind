"""Reproducible evaluation runner persisted to SQLite."""

import json
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.verifier import load_file_lines_safely, verify_citations_against_files
from app.config import Settings
from app.evaluation.metrics import (
    compute_case_reciprocal_rank,
    compute_fact_coverage,
    compute_mrr,
    compute_recall_at_k,
)
from app.exceptions import NotFoundError, ValidationError
from app.models import CodeChunkRecord, EvaluationRun, IndexedFile, Repository
from app.retrieval.hybrid_search import HybridRetriever
from app.schemas import (
    EvaluationCaseInput,
    EvaluationCaseResult,
    EvaluationRunRequest,
    EvaluationRunResponse,
)
from app.services.chat_service import ChatAndInvestigationService
from app.services.indexing_service import IndexingService

_SAMPLE_BENCHMARK_PATH = Path(__file__).parent / "sample_benchmark.json"


def load_sample_benchmark_cases(repo_identifier: str | None = None) -> tuple[str, list[EvaluationCaseInput]]:
    if not _SAMPLE_BENCHMARK_PATH.exists():
        return "Empty Benchmark", []
    data = json.loads(_SAMPLE_BENCHMARK_PATH.read_text(encoding="utf-8"))
    name = str(data.get("benchmark_name", "Sample Benchmark"))
    raw_cases = data.get("cases", [])
    parsed = [EvaluationCaseInput.model_validate(c) for c in raw_cases]
    if repo_identifier:
        matched = [c for c in parsed if c.repository_identifier == repo_identifier]
        return name, matched
    return name, parsed


def derive_repository_benchmark_cases(db: Session, repo: Repository, max_positive: int = 6) -> list[EvaluationCaseInput]:
    """Derive deterministic ground-truth symbol retrieval + abstention cases from indexed AST symbols."""
    files = db.scalars(
        select(IndexedFile)
        .where(IndexedFile.repository_id == repo.id, IndexedFile.language == "python")
        .order_by(IndexedFile.file_path.asc())
    ).all()

    cases: list[EvaluationCaseInput] = []
    seen_symbols: set[str] = set()
    for f in files:
        for sym in f.symbols_json or []:
            if not isinstance(sym, dict):
                continue
            name = str(sym.get("name", ""))
            if not name or name.startswith("_") or name in seen_symbols:
                continue
            start_line = int(sym.get("start_line", 1))
            end_line = int(sym.get("end_line", start_line))
            sym_type = str(sym.get("symbol_type", "function"))
            parent = sym.get("parent")
            qualified = f"{parent}.{name}" if parent else name
            seen_symbols.add(name)
            cases.append(
                EvaluationCaseInput(
                    case_id=f"ast_{len(cases) + 1}_{name}",
                    question=f"Where is the {sym_type} `{qualified}` defined and how is it implemented?",
                    repository_identifier=f"{repo.owner}/{repo.name}",
                    expected_answer_facts=[name],
                    expected_source_file=f.file_path,
                    expected_line_range=[start_line, end_line],
                    sufficient_evidence_exists=True,
                )
            )
            if len(cases) >= max_positive:
                break
        if len(cases) >= max_positive:
            break

    # Always include abstention test cases to verify negative-evidence behavior
    cases.append(
        EvaluationCaseInput(
            case_id="abstention_nonexistent_subsystem",
            question="Where is `quantum_flux_payment_ledger_orchestrator` implemented in this codebase?",
            repository_identifier=f"{repo.owner}/{repo.name}",
            expected_answer_facts=[],
            expected_source_file=None,
            expected_line_range=None,
            sufficient_evidence_exists=False,
        )
    )
    cases.append(
        EvaluationCaseInput(
            case_id="abstention_unsupported_telemetry",
            question="Which file handles `hyperion_satellite_uplink_calibration` retries?",
            repository_identifier=f"{repo.owner}/{repo.name}",
            expected_answer_facts=[],
            expected_source_file=None,
            expected_line_range=None,
            sufficient_evidence_exists=False,
        )
    )
    return cases


class EvaluationService:
    """Runs retrieval, citation validity, and abstention benchmarks against indexed repositories."""

    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        retriever: HybridRetriever,
        indexing_service: IndexingService,
        chat_service: ChatAndInvestigationService,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.retriever = retriever
        self.indexing_service = indexing_service
        self.chat_service = chat_service

    def run_evaluation(self, db: Session, request: EvaluationRunRequest) -> EvaluationRunResponse:
        repo = db.get(Repository, request.repository_id)
        if not repo:
            raise NotFoundError(f"Repository '{request.repository_id}' not found.")
        if repo.status not in {"indexed", "partial"} or repo.indexed_chunks_count == 0:
            raise ValidationError(
                f"Repository '{repo.owner}/{repo.name}' must be indexed before running evaluation."
            )

        self.indexing_service.ensure_bm25_loaded(db, repo.id, repo.commit_sha)
        top_k = request.top_k or self.settings.retrieval_top_k
        repo_ident = f"{repo.owner}/{repo.name}"

        if request.cases:
            benchmark_name = "Custom Request Benchmark"
            cases = request.cases
        else:
            sample_name, matched_sample = load_sample_benchmark_cases(repo_ident)
            if matched_sample:
                benchmark_name = sample_name
                cases = matched_sample
            else:
                benchmark_name = f"AST-Derived & Abstention Benchmark ({repo_ident})"
                cases = derive_repository_benchmark_cases(db, repo)

        if not cases:
            raise ValidationError("No evaluation test cases could be constructed for this repository.")

        # Load chunk fallback map for deterministic verification
        db_chunks = db.scalars(
            select(CodeChunkRecord).where(CodeChunkRecord.repository_id == repo.id)
        ).all()
        fallback_chunk_dicts = [
            {
                "file_path": c.file_path,
                "start_line": c.start_line,
                "end_line": c.end_line,
                "source_text": c.source_text,
            }
            for c in db_chunks
        ]
        repo_root = Path(repo.local_path) if repo.local_path else None

        case_results: list[EvaluationCaseResult] = []
        positive_hits: list[bool] = []
        positive_rrs: list[float] = []
        citation_valid_flags: list[bool] = []
        abstention_flags: list[bool] = []

        for case in cases:
            search_res = self.retriever.retrieve(
                query=case.question,
                repository_id=repo.id,
                commit_sha=repo.commit_sha,
                top_k=top_k,
                dense_top_k=self.settings.dense_top_k,
                bm25_top_k=self.settings.bm25_top_k,
                rrf_k=self.settings.rrf_k,
            )
            retrieved_items = [
                (r.file_path, r.start_line, r.end_line) for r in search_res.results
            ]
            retrieved_files = list(dict.fromkeys(r.file_path for r in search_res.results))

            # Verify top retrieved snippets deterministically against disk/indexed files
            candidate_paths = set(retrieved_files)
            file_lines = load_file_lines_safely(
                repo_root=repo_root,
                candidate_paths=candidate_paths,
                fallback_chunks=fallback_chunk_dicts,
            )
            proposed_citations = [
                {
                    "file_path": r.file_path,
                    "start_line": r.start_line,
                    "end_line": r.end_line,
                    "snippet": r.source_text,
                    "claim": f"Retrieved evidence for {case.case_id}",
                }
                for r in search_res.results[:3]
            ]
            verification = verify_citations_against_files(
                proposed_citations=proposed_citations,
                file_contents_by_path=file_lines,
                retrieved_chunks_count=len(search_res.results),
            )
            citation_valid = (
                len(verification.valid_citations) > 0 and len(verification.rejected_citations) == 0
            ) if search_res.results else (not case.sufficient_evidence_exists)

            fact_cov: float | None = None
            if case.sufficient_evidence_exists:
                hit, rr = compute_case_reciprocal_rank(
                    retrieved_items=retrieved_items,
                    expected_file=case.expected_source_file,
                    expected_line_range=case.expected_line_range,
                )
                positive_hits.append(hit)
                positive_rrs.append(rr)
                citation_valid_flags.append(citation_valid)

                if request.run_llm_quality_check:
                    from app.schemas import ChatRequest

                    chat_res = self.chat_service.ask_codebase(
                        db, ChatRequest(repository_id=repo.id, question=case.question, top_k=top_k)
                    )
                    fact_cov = compute_fact_coverage(chat_res.answer, case.expected_answer_facts)
                elif search_res.results:
                    combined_text = "\n".join(r.source_text for r in search_res.results)
                    fact_cov = compute_fact_coverage(combined_text, case.expected_answer_facts)

                passed = hit and citation_valid
                abstention_correct = None
                notes = (
                    f"Matched expected source '{case.expected_source_file}' (RR={rr:.2f})."
                    if hit
                    else f"Expected '{case.expected_source_file}' not found in top-{top_k}."
                )
            else:
                # Abstention case: check that neither BM25 matched non-existent unique tokens nor high dense similarity occurred
                # Also if LLM quality check enabled, verify agent returned insufficient_evidence
                hit = False
                rr = 0.0
                if request.run_llm_quality_check:
                    from app.schemas import ChatRequest

                    chat_res = self.chat_service.ask_codebase(
                        db, ChatRequest(repository_id=repo.id, question=case.question, top_k=top_k)
                    )
                    abstention_correct = chat_res.evidence_label == "insufficient_evidence"
                else:
                    # Without LLM, verify no BM25 lexical match and no strong dense match (>0.65)
                    has_strong_hit = any(
                        (r.bm25_score is not None and r.bm25_score > 0.0)
                        or (r.dense_score is not None and r.dense_score >= 0.72)
                        for r in search_res.results
                    )
                    abstention_correct = not has_strong_hit

                abstention_flags.append(abstention_correct)
                passed = abstention_correct
                notes = (
                    "Correctly identified insufficient evidence for out-of-scope query."
                    if abstention_correct
                    else "False positive retrieval match on out-of-scope abstention probe."
                )

            case_results.append(
                EvaluationCaseResult(
                    case_id=case.case_id,
                    question=case.question,
                    expected_source_file=case.expected_source_file,
                    expected_line_range=case.expected_line_range,
                    sufficient_evidence_exists=case.sufficient_evidence_exists,
                    retrieved_files=retrieved_files,
                    hit_at_k=hit,
                    reciprocal_rank=round(rr, 4),
                    citation_valid=citation_valid,
                    abstention_correct=abstention_correct,
                    fact_coverage=fact_cov,
                    passed=passed,
                    notes=notes,
                )
            )

        recall_k = compute_recall_at_k(positive_hits)
        mrr = compute_mrr(positive_rrs)
        cit_rate = (
            round(sum(1 for c in citation_valid_flags if c) / len(citation_valid_flags), 4)
            if citation_valid_flags
            else 0.0
        )
        abstention_acc = (
            round(sum(1 for a in abstention_flags if a) / len(abstention_flags), 4)
            if abstention_flags
            else None
        )
        passed_count = sum(1 for c in case_results if c.passed)

        config_snapshot = {
            "repository_id": repo.id,
            "repository_url": repo.url,
            "commit_sha": repo.commit_sha,
            "embedding_model": self.settings.embedding_model,
            "qdrant_collection": self.settings.qdrant_collection_name,
            "ollama_model": self.settings.ollama_model,
            "top_k": top_k,
            "dense_top_k": self.settings.dense_top_k,
            "bm25_top_k": self.settings.bm25_top_k,
            "rrf_k": self.settings.rrf_k,
            "llm_quality_check": request.run_llm_quality_check,
        }

        run = EvaluationRun(
            id=uuid.uuid4().hex[:12],
            repository_id=repo.id,
            benchmark_name=benchmark_name,
            total_cases=len(case_results),
            passed_cases=passed_count,
            recall_at_k=recall_k,
            mrr=mrr,
            citation_validity_rate=cit_rate,
            abstention_accuracy=abstention_acc,
            top_k=top_k,
            config_snapshot_json=config_snapshot,
            case_results_json=[c.model_dump() for c in case_results],
        )
        db.add(run)
        db.commit()
        db.refresh(run)

        return self._to_response(run)

    def list_results(
        self, db: Session, repository_id: str | None = None, limit: int = 20
    ) -> list[EvaluationRunResponse]:
        stmt = select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(limit)
        if repository_id:
            stmt = (
                select(EvaluationRun)
                .where(EvaluationRun.repository_id == repository_id)
                .order_by(EvaluationRun.created_at.desc())
                .limit(limit)
            )
        runs = db.scalars(stmt).all()
        return [self._to_response(r) for r in runs]

    @staticmethod
    def _to_response(run: EvaluationRun) -> EvaluationRunResponse:
        return EvaluationRunResponse(
            id=run.id,
            repository_id=run.repository_id,
            benchmark_name=run.benchmark_name,
            total_cases=run.total_cases,
            passed_cases=run.passed_cases,
            recall_at_k=run.recall_at_k,
            mrr=run.mrr,
            citation_validity_rate=run.citation_validity_rate,
            abstention_accuracy=run.abstention_accuracy,
            top_k=run.top_k,
            config_snapshot=dict(run.config_snapshot_json or {}),
            case_results=[
                EvaluationCaseResult.model_validate(c) for c in (run.case_results_json or [])
            ],
            created_at=run.created_at,
        )
