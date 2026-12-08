"""Pydantic v2 request, response, and domain schemas for RepoMind."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Health & Settings
# ---------------------------------------------------------------------------


class DependencyStatus(BaseModel):
    name: str
    status: Literal["connected", "unavailable", "degraded"]
    detail: str
    setup_hint: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    database_status: Literal["connected", "unavailable"]
    qdrant_status: Literal["connected", "unavailable"]
    ollama_status: Literal["connected", "unavailable", "degraded"]


class DependenciesHealthResponse(BaseModel):
    overall_status: Literal["ok", "degraded"]
    qdrant: DependencyStatus
    ollama: DependencyStatus
    embeddings: DependencyStatus


class RuntimeSettingsResponse(BaseModel):
    ollama_base_url: str
    ollama_model: str
    embedding_model: str
    embedding_dimension: int
    qdrant_url: str
    qdrant_collection_name: str
    retrieval_top_k: int
    dense_top_k: int
    bm25_top_k: int
    rrf_k: int
    max_repo_size_mb: int
    max_files_per_repo: int
    max_file_size_bytes: int
    agent_max_retrieval_attempts: int


class RuntimeSettingsUpdateRequest(BaseModel):
    retrieval_top_k: int | None = Field(default=None, ge=1, le=30)
    dense_top_k: int | None = Field(default=None, ge=1, le=50)
    bm25_top_k: int | None = Field(default=None, ge=1, le=50)
    rrf_k: int | None = Field(default=None, ge=1, le=200)
    ollama_model: str | None = Field(default=None, min_length=1, max_length=128)


# ---------------------------------------------------------------------------
# Repositories & Files
# ---------------------------------------------------------------------------


class RepositoryCreateRequest(BaseModel):
    url: str = Field(
        ...,
        description="Public GitHub HTTPS repository URL (e.g. https://github.com/owner/repo).",
        examples=["https://github.com/psf/requests"],
    )


class SymbolInfo(BaseModel):
    name: str
    symbol_type: Literal["function", "async_function", "class", "method", "module"]
    start_line: int
    end_line: int
    signature: str | None = None
    docstring: str | None = None
    parent: str | None = None


class CallReference(BaseModel):
    caller: str
    callee: str
    line: int
    relationship_type: Literal["statically_observed", "inferred"] = "statically_observed"


class RepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    owner: str
    url: str
    commit_sha: str | None = None
    default_branch: str | None = None
    status: str
    status_message: str | None = None
    indexed_files_count: int
    indexed_chunks_count: int
    skipped_files_count: int
    parse_warnings_count: int
    total_indexed_bytes: int
    last_indexed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class IndexTriggerResponse(BaseModel):
    repository_id: str
    status: str
    message: str


class IndexedFileSummary(BaseModel):
    file_path: str
    language: str
    line_count: int
    size_bytes: int
    symbol_count: int
    symbols: list[SymbolInfo] = Field(default_factory=list)
    imports: list[str] = Field(default_factory=list)
    parse_warning: str | None = None


class FileReferenceInfo(BaseModel):
    source_file: str
    target_symbol: str
    line: int
    caller: str
    relationship_type: Literal["statically_observed", "inferred"] = "statically_observed"


class IndexedFileDetailResponse(BaseModel):
    repository_id: str
    commit_sha: str
    file_path: str
    language: str
    line_count: int
    size_bytes: int
    content: str
    symbols: list[SymbolInfo] = Field(default_factory=list)
    imports: list[str] = Field(default_factory=list)
    calls: list[CallReference] = Field(default_factory=list)
    related_references: list[FileReferenceInfo] = Field(default_factory=list)
    parse_warning: str | None = None


# ---------------------------------------------------------------------------
# Retrieval, Citations & Agent Steps
# ---------------------------------------------------------------------------


class RetrievedEvidence(BaseModel):
    chunk_id: str
    file_path: str
    symbol_name: str
    symbol_type: str
    start_line: int
    end_line: int
    source_text: str
    dense_score: float | None = None
    bm25_score: float | None = None
    rrf_score: float
    retrieval_source: Literal["dense", "bm25", "hybrid"]


class Citation(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    snippet: str
    claim: str
    verified: bool = False
    verification_note: str | None = None


class InvestigationStep(BaseModel):
    step: str
    status: Literal["completed", "warning", "skipped", "failed"]
    summary: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class HypothesisItem(BaseModel):
    title: str
    explanation: str
    status: Literal["confirmed_finding", "inferred_hypothesis"]
    supporting_files: list[str] = Field(default_factory=list)


EvidenceLabel = Literal["strong_evidence", "partial_evidence", "insufficient_evidence"]


# ---------------------------------------------------------------------------
# Chat / Q&A
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    repository_id: str
    question: str = Field(..., min_length=2, max_length=4000)
    top_k: int | None = Field(default=None, ge=1, le=25)


class ChatResponse(BaseModel):
    query_id: str
    repository_id: str
    commit_sha: str | None = None
    question: str
    request_type: str
    answer: str
    evidence_label: EvidenceLabel
    uncertainty_notice: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    rejected_citations: list[Citation] = Field(default_factory=list)
    evidence: list[RetrievedEvidence] = Field(default_factory=list)
    investigation_steps: list[InvestigationStep] = Field(default_factory=list)
    dependency_relations: list[CallReference] = Field(default_factory=list)
    execution_ms: int
    model_used: str
    llm_available: bool = True


class QueryHistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    repository_id: str
    question: str
    request_type: str
    answer: str
    evidence_label: str
    uncertainty_notice: str | None = None
    citations_json: list[dict[str, Any]]
    execution_ms: int
    created_at: datetime


# ---------------------------------------------------------------------------
# Bug Investigations
# ---------------------------------------------------------------------------


class InvestigationCreateRequest(BaseModel):
    repository_id: str
    bug_description: str = Field(..., min_length=3, max_length=6000)
    stack_trace: str | None = Field(default=None, max_length=12000)


class InvestigationResponse(BaseModel):
    id: str
    repository_id: str
    commit_sha: str | None = None
    bug_description: str
    stack_trace: str | None = None
    status: Literal["pending", "running", "completed", "failed"]
    current_step: str | None = None
    root_cause_summary: str | None = None
    confirmed_findings: list[str] = Field(default_factory=list)
    hypotheses: list[HypothesisItem] = Field(default_factory=list)
    diagnostic_steps: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    evidence: list[RetrievedEvidence] = Field(default_factory=list)
    investigation_steps: list[InvestigationStep] = Field(default_factory=list)
    evidence_label: EvidenceLabel | None = None
    uncertainty_notice: str | None = None
    error_message: str | None = None
    execution_ms: int = 0
    created_at: datetime
    completed_at: datetime | None = None


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


class EvaluationCaseInput(BaseModel):
    case_id: str
    question: str
    repository_identifier: str | None = None
    expected_answer_facts: list[str] = Field(default_factory=list)
    expected_source_file: str | None = None
    expected_line_range: list[int] | None = None  # [start_line, end_line]
    sufficient_evidence_exists: bool = True


class EvaluationRunRequest(BaseModel):
    repository_id: str
    top_k: int | None = Field(default=None, ge=1, le=25)
    run_llm_quality_check: bool = False
    cases: list[EvaluationCaseInput] | None = None


class EvaluationCaseResult(BaseModel):
    case_id: str
    question: str
    expected_source_file: str | None = None
    expected_line_range: list[int] | None = None
    sufficient_evidence_exists: bool
    retrieved_files: list[str] = Field(default_factory=list)
    hit_at_k: bool
    reciprocal_rank: float
    citation_valid: bool
    abstention_correct: bool | None = None
    fact_coverage: float | None = None
    passed: bool
    notes: str | None = None


class EvaluationRunResponse(BaseModel):
    id: str
    repository_id: str
    benchmark_name: str
    total_cases: int
    passed_cases: int
    recall_at_k: float
    mrr: float
    citation_validity_rate: float
    abstention_accuracy: float | None = None
    top_k: int
    config_snapshot: dict[str, Any]
    case_results: list[EvaluationCaseResult]
    created_at: datetime
