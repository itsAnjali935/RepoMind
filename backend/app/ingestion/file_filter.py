"""Repository file filtering with size, binary, directory, and traversal safeguards."""

import os
from dataclasses import dataclass
from pathlib import Path

IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "target",
    ".next",
    ".nuxt",
    "coverage",
    "htmlcov",
    ".tox",
    ".eggs",
    ".idea",
    ".vscode",
}

IGNORED_FILENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "pipfile.lock",
}

LANGUAGE_EXTENSIONS: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".md": "markdown",
    ".rst": "text",
    ".txt": "text",
    ".toml": "toml",
}

# Reserved extension table for planned JS/TS ingestion support
PLANNED_LANGUAGE_EXTENSIONS: dict[str, str] = {
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
}


@dataclass(frozen=True)
class FilteredFile:
    relative_path: str
    absolute_path: Path
    language: str
    size_bytes: int


@dataclass(frozen=True)
class FileFilterResult:
    included_files: list[FilteredFile]
    skipped_count: int
    total_bytes: int
    limit_reached: bool = False


def _is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample


def collect_indexable_files(
    repo_root: Path,
    max_files: int = 1000,
    max_file_size_bytes: int = 524288,
    max_total_bytes: int = 20971520,
) -> FileFilterResult:
    """Walk repo_root safely and select supported source and documentation files."""
    resolved_root = repo_root.resolve()
    included: list[FilteredFile] = []
    skipped = 0
    total_bytes = 0
    limit_reached = False

    for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
        # Prune ignored directories in-place
        dirnames[:] = sorted(
            d for d in dirnames if d not in IGNORED_DIRS and not d.endswith(".egg-info")
        )

        for filename in sorted(filenames):
            file_path = Path(dirpath) / filename
            if file_path.is_symlink():
                skipped += 1
                continue

            try:
                resolved_file = file_path.resolve()
                if not resolved_file.is_relative_to(resolved_root):
                    skipped += 1
                    continue
            except OSError:
                skipped += 1
                continue

            lower_name = filename.lower()
            if lower_name in IGNORED_FILENAMES or lower_name.endswith((".min.js", ".min.css")):
                skipped += 1
                continue

            ext = file_path.suffix.lower()
            language = LANGUAGE_EXTENSIONS.get(ext)
            if not language:
                skipped += 1
                continue

            try:
                size_bytes = resolved_file.stat().st_size
            except OSError:
                skipped += 1
                continue

            if size_bytes == 0 or size_bytes > max_file_size_bytes:
                skipped += 1
                continue

            try:
                with resolved_file.open("rb") as fh:
                    sample = fh.read(2048)
                if _is_binary_bytes(sample):
                    skipped += 1
                    continue
            except OSError:
                skipped += 1
                continue

            if len(included) >= max_files or (total_bytes + size_bytes) > max_total_bytes:
                limit_reached = True
                skipped += 1
                continue

            rel_path = resolved_file.relative_to(resolved_root).as_posix()
            included.append(
                FilteredFile(
                    relative_path=rel_path,
                    absolute_path=resolved_file,
                    language=language,
                    size_bytes=size_bytes,
                )
            )
            total_bytes += size_bytes

    return FileFilterResult(
        included_files=included,
        skipped_count=skipped,
        total_bytes=total_bytes,
        limit_reached=limit_reached,
    )
