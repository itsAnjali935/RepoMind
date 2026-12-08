"""Service layer for codebase Q&A and bug investigations via LangGraph."""

import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.agent.graph import build_investigation_graph
from app.agent.nodes import AgentDependencies, RepoFileSnapshot
from app.agent.state import InvestigationState
from app.config import Settings
from app.exceptions import NotFoundError, ValidationError
from app.models import IndexedFile, Investigation, QueryHistory, Repository
from app.retrieval.hybrid_search import HybridRetriever
from app.schemas import (
    CallReference,
    ChatRequest,
    ChatResponse,
    Citation,
    HypothesisItem,
    InvestigationCreateRequest,
    InvestigationResponse,
    InvestigationStep,
    QueryHistoryItem,
    RetrievedEvidence,
)
from app.services.indexing_service import IndexingService
from app.services.llm_provider import LLMProvider


def _build_snapshot_loader(session_factory: sessionmaker[Session]):
    def _load(repository_id: str) -> RepoFileSnapshot:
        with session_factory() as db:
            repo = db.get(Repository, repository_id)
            repo_root = Path(repo.local_path) if repo and repo.local_path else None
            files = db.scalars(
                select(IndexedFile).where(IndexedFile.repository_id == repository_id)
            ).all()
            file_map: dict[str, dict[str, Any]] = {}
            for f in files:
                file_map[f.file_path] = {
                    "imports": list(f.imports_json or []),
                    "calls": list(f.calls_json or []),
                    "symbols": list(f.symbols_json or []),
                    "line_count": f.line_count,
                }
            return RepoFileSnapshot(repo_root=repo_root, indexed_files=file_map)

    return _load


class ChatAndInvestigationService:
    """Runs LangGraph workflows for both Q&A and async bug investigations."""

    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        retriever: HybridRetriever,
        llm_provider: LLMProvider,
        indexing_service: IndexingService,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.retriever = retriever
        self.llm_provider = llm_provider
        self.indexing_service = indexing_service

    def _compile_graph(self):
        deps = AgentDependencies(
            retriever=self.retriever,
            llm_provider=self.llm_provider,
            settings=self.settings,
            load_repo_snapshot=_build_snapshot_loader(self.session_factory),
        )
        return build_investigation_graph(deps)

    def _validate_indexed_repo(self, db: Session, repository_id: str) -> Repository:
        repo = db.get(Repository, repository_id)
        if not repo:
            raise NotFoundError(f"Repository '{repository_id}' not found.")
        if repo.status not in {"indexed", "partial"} or repo.indexed_chunks_count == 0:
            raise ValidationError(
                f"Repository '{repo.owner}/{repo.name}' is not indexed yet (status='{repo.status}')."
            )
        self.indexing_service.ensure_bm25_loaded(db, repo.id, repo.commit_sha)
        return repo

    def ask_codebase(self, db: Session, request: ChatRequest) -> ChatResponse:
        repo = self._validate_indexed_repo(db, request.repository_id)
        started = time.perf_counter()

        graph = self._compile_graph()
        initial_state: InvestigationState = {
            "repository_id": repo.id,
            "commit_sha": repo.commit_sha or "unknown",
            "user_query": request.question,
            "stack_trace": None,
            "top_k": request.top_k or self.settings.retrieval_top_k,
            "retry_count": 0,
            "investigation_steps": [],
        }
        final_state = graph.invoke(initial_state)
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        citations = [Citation.model_validate(c) for c in final_state.get("evidence", [])]
        rejected = [Citation.model_validate(c) for c in final_state.get("rejected_citations", [])]
        evidence = [RetrievedEvidence.model_validate(e) for e in final_state.get("retrieved_chunks", [])]
        steps = [InvestigationStep.model_validate(s) for s in final_state.get("investigation_steps", [])]
        dep_edges = [
            CallReference(
                caller=str(e.get("caller", "<module>")),
                callee=str(e.get("callee", "")),
                line=int(e.get("line", 1)),
                relationship_type=e.get("relationship_type", "statically_observed"),
            )
            for e in final_state.get("dependency_edges", [])
        ]

        query_id = uuid.uuid4().hex[:12]
        history_row = QueryHistory(
            id=query_id,
            repository_id=repo.id,
            question=request.question,
            request_type=final_state.get("request_type", "general_code"),
            answer=final_state.get("final_answer", ""),
            evidence_label=final_state.get("evidence_label", "insufficient_evidence"),
            uncertainty_notice=final_state.get("uncertainty_notice"),
            citations_json=[c.model_dump() for c in citations],
            evidence_json=[e.model_dump() for e in evidence],
            steps_json=[s.model_dump() for s in steps],
            execution_ms=elapsed_ms,
        )
        db.add(history_row)
        db.commit()

        return ChatResponse(
            query_id=query_id,
            repository_id=repo.id,
            commit_sha=repo.commit_sha,
            question=request.question,
            request_type=final_state.get("request_type", "general_code"),
            answer=final_state.get("final_answer", ""),
            evidence_label=final_state.get("evidence_label", "insufficient_evidence"),
            uncertainty_notice=final_state.get("uncertainty_notice"),
            citations=citations,
            rejected_citations=rejected,
            evidence=evidence,
            investigation_steps=steps,
            dependency_relations=dep_edges,
            execution_ms=elapsed_ms,
            model_used=self.llm_provider.model_name,
            llm_available=bool(final_state.get("llm_available", True)),
        )

    def list_recent_queries(
        self,
        db: Session,
        repository_id: str | None = None,
        limit: int = 15,
    ) -> list[QueryHistoryItem]:
        stmt = select(QueryHistory).order_by(QueryHistory.created_at.desc()).limit(limit)
        if repository_id:
            stmt = (
                select(QueryHistory)
                .where(QueryHistory.repository_id == repository_id)
                .order_by(QueryHistory.created_at.desc())
                .limit(limit)
            )
        rows = db.scalars(stmt).all()
        return [QueryHistoryItem.model_validate(r) for r in rows]

    def create_investigation(
        self, db: Session, request: InvestigationCreateRequest
    ) -> InvestigationResponse:
        repo = self._validate_indexed_repo(db, request.repository_id)
        inv = Investigation(
            id=uuid.uuid4().hex[:12],
            repository_id=repo.id,
            commit_sha=repo.commit_sha,
            bug_description=request.bug_description,
            stack_trace=request.stack_trace,
            status="pending",
            current_step="Queued for investigation",
        )
        db.add(inv)
        db.commit()
        db.refresh(inv)
        return self._to_investigation_response(inv)

    def run_investigation_job(self, investigation_id: str) -> None:
        with self.session_factory() as db:
            inv = db.get(Investigation, investigation_id)
            if not inv:
                return
            repo = db.get(Repository, inv.repository_id)
            if not repo:
                inv.status = "failed"
                inv.error_message = "Target repository no longer exists."
                db.commit()
                return

            started = time.perf_counter()
            try:
                inv.status = "running"
                inv.current_step = "Running LangGraph bug investigation workflow..."
                db.commit()

                self.indexing_service.ensure_bm25_loaded(db, repo.id, repo.commit_sha)
                graph = self._compile_graph()
                initial_state: InvestigationState = {
                    "repository_id": repo.id,
                    "commit_sha": repo.commit_sha or "unknown",
                    "user_query": inv.bug_description,
                    "stack_trace": inv.stack_trace,
                    "request_type": "bug_investigation",
                    "top_k": self.settings.retrieval_top_k,
                    "retry_count": 0,
                    "investigation_steps": [],
                }
                final_state = graph.invoke(initial_state)

                elapsed_ms = int((time.perf_counter() - started) * 1000)
                inv.status = "completed"
                inv.current_step = "Completed"
                inv.root_cause_summary = (
                    final_state.get("root_cause_summary") or final_state.get("final_answer")
                )
                inv.confirmed_findings_json = final_state.get("confirmed_findings", [])
                inv.hypotheses_json = final_state.get("hypotheses", [])
                inv.diagnostic_steps_json = final_state.get("diagnostic_steps", [])
                inv.citations_json = final_state.get("evidence", [])
                inv.evidence_json = final_state.get("retrieved_chunks", [])
                inv.investigation_steps_json = final_state.get("investigation_steps", [])
                inv.evidence_label = final_state.get("evidence_label", "insufficient_evidence")
                inv.uncertainty_notice = final_state.get("uncertainty_notice")
                inv.error_message = final_state.get("error_message")
                inv.execution_ms = elapsed_ms
                inv.completed_at = datetime.now(UTC)
                db.commit()
            except Exception as exc:
                inv.status = "failed"
                inv.current_step = "Failed"
                inv.error_message = f"Investigation failed: {str(exc)[:300]}"
                inv.completed_at = datetime.now(UTC)
                db.commit()

    def get_investigation(self, db: Session, investigation_id: str) -> InvestigationResponse:
        inv = db.get(Investigation, investigation_id)
        if not inv:
            raise NotFoundError(f"Investigation '{investigation_id}' not found.")
        return self._to_investigation_response(inv)

    def list_investigations(
        self, db: Session, repository_id: str | None = None, limit: int = 20
    ) -> list[InvestigationResponse]:
        stmt = select(Investigation).order_by(Investigation.created_at.desc()).limit(limit)
        if repository_id:
            stmt = (
                select(Investigation)
                .where(Investigation.repository_id == repository_id)
                .order_by(Investigation.created_at.desc())
                .limit(limit)
            )
        rows = db.scalars(stmt).all()
        return [self._to_investigation_response(r) for r in rows]

    @staticmethod
    def _to_investigation_response(inv: Investigation) -> InvestigationResponse:
        hypotheses: list[HypothesisItem] = []
        for raw_h in inv.hypotheses_json or []:
            if isinstance(raw_h, dict):
                status_val = (
                    "confirmed_finding"
                    if raw_h.get("status") == "confirmed_finding"
                    else "inferred_hypothesis"
                )
                hypotheses.append(
                    HypothesisItem(
                        title=str(raw_h.get("title", "Hypothesis")),
                        explanation=str(raw_h.get("explanation", "")),
                        status=status_val,
                        supporting_files=[str(f) for f in raw_h.get("supporting_files", [])],
                    )
                )

        return InvestigationResponse(
            id=inv.id,
            repository_id=inv.repository_id,
            commit_sha=inv.commit_sha,
            bug_description=inv.bug_description,
            stack_trace=inv.stack_trace,
            status=inv.status,  # type: ignore[arg-type]
            current_step=inv.current_step,
            root_cause_summary=inv.root_cause_summary,
            confirmed_findings=list(inv.confirmed_findings_json or []),
            hypotheses=hypotheses,
            diagnostic_steps=list(inv.diagnostic_steps_json or []),
            citations=[Citation.model_validate(c) for c in (inv.citations_json or [])],
            evidence=[RetrievedEvidence.model_validate(e) for e in (inv.evidence_json or [])],
            investigation_steps=[
                InvestigationStep.model_validate(s) for s in (inv.investigation_steps_json or [])
            ],
            evidence_label=inv.evidence_label,  # type: ignore[arg-type]
            uncertainty_notice=inv.uncertainty_notice,
            error_message=inv.error_message,
            execution_ms=inv.execution_ms,
            created_at=inv.created_at,
            completed_at=inv.completed_at,
        )
