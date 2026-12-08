"""SQLAlchemy ORM models for RepoMind persistent state."""

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Repository(Base):
    """Registered GitHub repository and its indexing metadata."""

    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    owner: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    local_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    default_branch: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # Indexing state: pending | cloning | indexing | indexed | partial | failed
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    indexed_files_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    indexed_chunks_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    skipped_files_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parse_warnings_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_indexed_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    files: Mapped[list["IndexedFile"]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )
    chunks: Mapped[list["CodeChunkRecord"]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )
    queries: Mapped[list["QueryHistory"]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )
    investigations: Mapped[list["Investigation"]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )


class IndexedFile(Base):
    """Metadata and parsed symbol inventory for an indexed file."""

    __tablename__ = "indexed_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    repository_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True, nullable=False
    )
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    language: Mapped[str] = mapped_column(String(32), nullable=False)
    line_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    symbols_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    imports_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    calls_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    parse_warning: Mapped[str | None] = mapped_column(Text, nullable=True)

    repository: Mapped["Repository"] = relationship(back_populates="files")


class CodeChunkRecord(Base):
    """Persisted code chunks for BM25 indexing, verification, and metadata lookup."""

    __tablename__ = "code_chunks"

    chunk_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    repository_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True, nullable=False
    )
    commit_sha: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), index=True, nullable=False)
    language: Mapped[str] = mapped_column(String(32), nullable=False)
    symbol_name: Mapped[str] = mapped_column(String(255), nullable=False)
    symbol_type: Mapped[str] = mapped_column(String(64), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)

    repository: Mapped["Repository"] = relationship(back_populates="chunks")


class QueryHistory(Base):
    """Persisted Q&A queries and results for dashboard and auditability."""

    __tablename__ = "query_history"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True, nullable=False
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    request_type: Mapped[str] = mapped_column(String(64), nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_label: Mapped[str] = mapped_column(String(64), nullable=False)
    uncertainty_notice: Mapped[str | None] = mapped_column(Text, nullable=True)
    citations_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    evidence_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    steps_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    execution_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    repository: Mapped["Repository"] = relationship(back_populates="queries")


class Investigation(Base):
    """Bug investigation job and structured diagnostic report."""

    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True, nullable=False
    )
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bug_description: Mapped[str] = mapped_column(Text, nullable=False)
    stack_trace: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    current_step: Mapped[str | None] = mapped_column(String(128), nullable=True)

    root_cause_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    confirmed_findings_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    hypotheses_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    diagnostic_steps_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    citations_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    evidence_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    investigation_steps_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    evidence_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    uncertainty_notice: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    repository: Mapped["Repository"] = relationship(back_populates="investigations")


class EvaluationRun(Base):
    """Stored benchmark evaluation run with configuration and metrics."""

    __tablename__ = "evaluation_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("repositories.id", ondelete="CASCADE"), index=True, nullable=False
    )
    benchmark_name: Mapped[str] = mapped_column(String(255), nullable=False)
    total_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    passed_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    recall_at_k: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mrr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    citation_validity_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    abstention_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    top_k: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    config_snapshot_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    case_results_json: Mapped[list[dict]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
