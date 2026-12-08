"""Repository registration, file browsing, and cross-file reference queries."""

import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions import ConflictError, NotFoundError, ValidationError
from app.ingestion.url_validator import (
    validate_public_github_url,
    verify_public_host_and_reachability,
)
from app.models import IndexedFile, Repository
from app.schemas import (
    CallReference,
    FileReferenceInfo,
    IndexedFileDetailResponse,
    IndexedFileSummary,
    RepositoryResponse,
    SymbolInfo,
)


class RepositoryService:
    """Manages repository records and safe source inspection."""

    def register_repository(
        self,
        db: Session,
        raw_url: str,
        check_remote: bool = True,
    ) -> RepositoryResponse:
        validated = validate_public_github_url(raw_url)
        existing = db.scalar(
            select(Repository).where(Repository.url == validated.normalized_url)
        )
        if existing:
            raise ConflictError(
                f"Repository '{validated.owner}/{validated.repo}' is already registered (id={existing.id})."
            )

        if check_remote:
            verify_public_host_and_reachability(validated, check_remote_http=True)

        repo = Repository(
            id=uuid.uuid4().hex[:12],
            name=validated.repo,
            owner=validated.owner,
            url=validated.normalized_url,
            status="pending",
            status_message="Repository registered. Trigger indexing to clone and embed source files.",
        )
        db.add(repo)
        db.commit()
        db.refresh(repo)
        return RepositoryResponse.model_validate(repo)

    def list_repositories(self, db: Session) -> list[RepositoryResponse]:
        repos = db.scalars(select(Repository).order_by(Repository.created_at.desc())).all()
        return [RepositoryResponse.model_validate(r) for r in repos]

    def get_repository(self, db: Session, repo_id: str) -> Repository:
        repo = db.get(Repository, repo_id)
        if not repo:
            raise NotFoundError(f"Repository '{repo_id}' not found.")
        return repo

    def get_repository_response(self, db: Session, repo_id: str) -> RepositoryResponse:
        repo = self.get_repository(db, repo_id)
        return RepositoryResponse.model_validate(repo)

    def list_indexed_files(self, db: Session, repo_id: str) -> list[IndexedFileSummary]:
        self.get_repository(db, repo_id)
        files = db.scalars(
            select(IndexedFile)
            .where(IndexedFile.repository_id == repo_id)
            .order_by(IndexedFile.file_path.asc())
        ).all()
        return [
            IndexedFileSummary(
                file_path=f.file_path,
                language=f.language,
                line_count=f.line_count,
                size_bytes=f.size_bytes,
                symbol_count=len(f.symbols_json or []),
                symbols=[SymbolInfo.model_validate(s) for s in (f.symbols_json or [])],
                imports=list(f.imports_json or []),
                parse_warning=f.parse_warning,
            )
            for f in files
        ]

    def get_indexed_file_detail(
        self,
        db: Session,
        repo_id: str,
        file_path: str,
    ) -> IndexedFileDetailResponse:
        repo = self.get_repository(db, repo_id)
        clean_path = file_path.strip().lstrip("/").replace("\\", "/")
        if not clean_path or ".." in clean_path.split("/"):
            raise ValidationError("Invalid file path.")

        indexed_file = db.scalar(
            select(IndexedFile).where(
                IndexedFile.repository_id == repo_id,
                IndexedFile.file_path == clean_path,
            )
        )
        if not indexed_file:
            raise NotFoundError(f"Indexed file '{clean_path}' not found in repository '{repo_id}'.")

        if not repo.local_path:
            raise NotFoundError("Repository source workspace is not available on disk; please re-index.")

        repo_root = Path(repo.local_path).resolve()
        target = (repo_root / clean_path).resolve()
        if not target.is_relative_to(repo_root) or not target.is_file():
            raise ValidationError("Requested file path is outside repository boundaries or missing.")

        content = target.read_text(encoding="utf-8", errors="replace")

        # Find related cross-file references pointing to symbols defined in this file
        defined_symbols = {
            s.get("name")
            for s in (indexed_file.symbols_json or [])
            if isinstance(s, dict) and s.get("name")
        }
        related_refs: list[FileReferenceInfo] = []
        if defined_symbols:
            other_files = db.scalars(
                select(IndexedFile).where(
                    IndexedFile.repository_id == repo_id,
                    IndexedFile.file_path != clean_path,
                )
            ).all()
            for other in other_files:
                for call in other.calls_json or []:
                    callee = str(call.get("callee", ""))
                    short_callee = callee.split(".")[-1]
                    if short_callee in defined_symbols:
                        related_refs.append(
                            FileReferenceInfo(
                                source_file=other.file_path,
                                target_symbol=callee,
                                line=int(call.get("line", 1)),
                                caller=str(call.get("caller", "<module>")),
                                relationship_type="statically_observed",
                            )
                        )
                        if len(related_refs) >= 50:
                            break
                if len(related_refs) >= 50:
                    break

        return IndexedFileDetailResponse(
            repository_id=repo.id,
            commit_sha=indexed_file.commit_sha,
            file_path=indexed_file.file_path,
            language=indexed_file.language,
            line_count=indexed_file.line_count,
            size_bytes=indexed_file.size_bytes,
            content=content,
            symbols=[SymbolInfo.model_validate(s) for s in (indexed_file.symbols_json or [])],
            imports=list(indexed_file.imports_json or []),
            calls=[CallReference.model_validate(c) for c in (indexed_file.calls_json or [])],
            related_references=related_refs,
            parse_warning=indexed_file.parse_warning,
        )
