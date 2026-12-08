"""Typed state definition for the RepoMind LangGraph investigation workflow."""

from typing import Any, Literal, TypedDict

RequestType = Literal["general_code", "architecture", "dependency", "bug_investigation"]
EvidenceLabel = Literal["strong_evidence", "partial_evidence", "insufficient_evidence"]


class InvestigationState(TypedDict, total=False):
    repository_id: str
    commit_sha: str
    user_query: str
    stack_trace: str | None
    request_type: RequestType
    top_k: int

    # Query refinement & retrieval
    search_queries: list[str]
    extracted_symbols: list[str]
    extracted_files: list[str]
    retrieved_chunks: list[dict[str, Any]]
    retrieval_warnings: list[str]

    # Analysis & hypotheses
    dependency_edges: list[dict[str, Any]]
    confirmed_findings: list[str]
    hypotheses: list[dict[str, Any]]
    diagnostic_steps: list[str]

    # Answer & verification
    proposed_citations: list[dict[str, Any]]
    evidence: list[dict[str, Any]]  # Verified citations
    rejected_citations: list[dict[str, Any]]
    investigation_steps: list[dict[str, Any]]
    verification_results: dict[str, Any]
    retry_count: int

    final_answer: str
    root_cause_summary: str | None
    evidence_label: EvidenceLabel
    uncertainty_notice: str | None
    llm_available: bool
    llm_flagged_insufficient: bool
    status: str
    error_message: str | None
