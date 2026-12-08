"""Background repository cloning, AST parsing, embedding, and Qdrant/BM25 indexing."""

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.exceptions import DependencyUnavailableError, ValidationError
from app.ingestion.chunker import CodeChunk, chunk_source_file
from app.ingestion.file_filter import collect_indexable_files
from app.ingestion.git_loader import clone_public_repository
from app.ingestion.python_parser import get_parser_for_language
from app.models import CodeChunkRecord, IndexedFile, Repository
from app.retrieval.embeddings import EmbeddingProvider
from app.retrieval.keyword_search import BM25IndexManager
from app.retrieval.qdrant_store import QdrantStore


class IndexingService:
    """Orchestrates safe repository ingestion and dual Qdrant + BM25 indexing."""

    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        embedding_provider: EmbeddingProvider,
        qdrant_store: QdrantStore,
        bm25_manager: BM25IndexManager,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.embedding_provider = embedding_provider
        self.qdrant_store = qdrant_store
        self.bm25_manager = bm25_manager

    def ensure_bm25_loaded(self, db: Session, repository_id: str, commit_sha: str | None) -> None:
        """Rebuild in-memory BM25 index from SQLite chunks if missing after a restart."""
        if self.bm25_manager.has_index(repository_id, commit_sha=commit_sha):
            return
        stmt = select(CodeChunkRecord).where(CodeChunkRecord.repository_id == repository_id)
        if commit_sha:
            stmt = stmt.where(CodeChunkRecord.commit_sha == commit_sha)
        records = db.scalars(stmt).all()
        if not records:
            return
        repo = db.get(Repository, repository_id)
        repo_url = repo.url if repo else ""
        chunks = [
            CodeChunk(
                chunk_id=r.chunk_id,
                repository_id=r.repository_id,
                repository_url=repo_url,
                commit_sha=r.commit_sha,
                file_path=r.file_path,
                language=r.language,
                symbol_name=r.symbol_name,
                symbol_type=r.symbol_type,
                start_line=r.start_line,
                end_line=r.end_line,
                source_text=r.source_text,
            )
            for r in records
        ]
        eff_sha = commit_sha or records[0].commit_sha
        self.bm25_manager.build_index(repository_id, eff_sha, chunks)

    def run_indexing_job(self, repository_id: str) -> None:
        """Background task entrypoint to clone, parse, chunk, embed, and store a repository."""
        with self.session_factory() as db:
            repo = db.get(Repository, repository_id)
            if not repo:
                return

            try:
                repo.status = "cloning"
                repo.status_message = "Cloning public repository safely..."
                db.commit()

                dest_dir = Path(self.settings.repos_workspace_dir).resolve() / repo.id
                cloned = clone_public_repository(
                    repo_url=repo.url,
                    target_dir=dest_dir,
                    max_repo_size_mb=self.settings.max_repo_size_mb,
                    timeout_seconds=self.settings.git_clone_timeout_seconds,
                )

                repo.local_path = str(cloned.local_path)
                repo.commit_sha = cloned.commit_sha
                repo.default_branch = cloned.default_branch
                repo.status = "indexing"
                repo.status_message = "Filtering, parsing Python AST, and creating chunks..."
                db.commit()

                self.index_local_directory(
                    db=db,
                    repo=repo,
                    local_path=cloned.local_path,
                    commit_sha=cloned.commit_sha,
                )
            except ValidationError as exc:
                repo.status = "failed"
                repo.status_message = exc.message
                db.commit()
            except Exception as exc:
                repo.status = "failed"
                repo.status_message = f"Indexing failed: {str(exc)[:300]}"
                db.commit()

    def index_local_directory(
        self,
        db: Session,
        repo: Repository,
        local_path: Path,
        commit_sha: str,
    ) -> None:
        """Index an already-present local directory (also reusable in tests)."""
        filter_res = collect_indexable_files(
            repo_root=local_path,
            max_files=self.settings.max_files_per_repo,
            max_file_size_bytes=self.settings.max_file_size_bytes,
            max_total_bytes=self.settings.max_total_indexed_bytes,
        )

        # Clear previous revision data in SQLite before storing new revision
        db.execute(delete(CodeChunkRecord).where(CodeChunkRecord.repository_id == repo.id))
        db.execute(delete(IndexedFile).where(IndexedFile.repository_id == repo.id))
        db.flush()

        all_chunks: list[CodeChunk] = []
        parse_warnings = 0
        file_records: list[IndexedFile] = []

        for f in filter_res.included_files:
            source = f.absolute_path.read_text(encoding="utf-8", errors="replace")
            line_count = len(source.splitlines())
            parser = get_parser_for_language(f.language)
            parsed = parser.parse(source, f.relative_path)
            if parsed.parse_warning:
                parse_warnings += 1

            file_records.append(
                IndexedFile(
                    repository_id=repo.id,
                    commit_sha=commit_sha,
                    file_path=f.relative_path,
                    language=f.language,
                    line_count=line_count,
                    size_bytes=f.size_bytes,
                    symbols_json=[s.model_dump() for s in parsed.symbols],
                    imports_json=parsed.imports,
                    calls_json=[c.model_dump() for c in parsed.calls],
                    parse_warning=parsed.parse_warning,
                )
            )

            chunks = chunk_source_file(
                source=source,
                file_path=f.relative_path,
                language=f.language,
                parsed=parsed,
                repository_id=repo.id,
                repository_url=repo.url,
                commit_sha=commit_sha,
            )
            all_chunks.extend(chunks)

        db.add_all(file_records)
        chunk_records = [
            CodeChunkRecord(
                chunk_id=c.chunk_id,
                repository_id=c.repository_id,
                commit_sha=c.commit_sha,
                file_path=c.file_path,
                language=c.language,
                symbol_name=c.symbol_name,
                symbol_type=c.symbol_type,
                start_line=c.start_line,
                end_line=c.end_line,
                source_text=c.source_text,
            )
            for c in all_chunks
        ]
        db.add_all(chunk_records)

        # Build BM25 index immediately so keyword retrieval works even if Qdrant is down
        self.bm25_manager.build_index(repo.id, commit_sha, all_chunks)

        # Attempt embedding + Qdrant upsert
        qdrant_warning: str | None = None
        if all_chunks:
            try:
                texts = [
                    f"File: {c.file_path}\nSymbol: {c.symbol_name} ({c.symbol_type})\n{c.source_text}"
                    for c in all_chunks
                ]
                vectors = self.embedding_provider.embed_texts(
                    texts, batch_size=self.settings.embedding_batch_size
                )
                self.qdrant_store.delete_repository_chunks(repo.id)
                self.qdrant_store.upsert_chunks(all_chunks, vectors)
            except DependencyUnavailableError as exc:
                qdrant_warning = exc.message

        repo.local_path = str(local_path)
        repo.commit_sha = commit_sha
        repo.indexed_files_count = len(file_records)
        repo.indexed_chunks_count = len(all_chunks)
        repo.skipped_files_count = filter_res.skipped_count
        repo.parse_warnings_count = parse_warnings
        repo.total_indexed_bytes = filter_res.total_bytes
        repo.last_indexed_at = datetime.now(UTC)

        if qdrant_warning or parse_warnings > 0 or filter_res.limit_reached:
            notes = []
            if qdrant_warning:
                notes.append(f"Vector indexing skipped ({qdrant_warning}); BM25 index is active.")
            if parse_warnings > 0:
                notes.append(f"{parse_warnings} file(s) had Python syntax warnings and used line chunking.")
            if filter_res.limit_reached:
                notes.append("Configured file/content limit reached; remaining files skipped.")
            repo.status = "partial"
            repo.status_message = " ".join(notes)
        else:
            repo.status = "indexed"
            repo.status_message = (
                f"Successfully indexed {len(file_records)} files into {len(all_chunks)} chunks."
            )

        db.commit()
