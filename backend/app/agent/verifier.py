"""Deterministic evidence and citation verification against indexed repository files."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.schemas import Citation, EvidenceLabel

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


@dataclass
class VerificationReport:
    valid_citations: list[Citation]
    rejected_citations: list[Citation]
    evidence_label: EvidenceLabel
    uncertainty_notice: str | None
    checks_summary: dict[str, Any]


def _normalize_tokens(text: str) -> set[str]:
    return {tok.lower() for tok in _TOKEN_RE.findall(text) if len(tok) >= 2}


def _snippet_matches_lines(claimed_snippet: str, actual_text: str) -> bool:
    claimed_clean = " ".join(claimed_snippet.split())
    actual_clean = " ".join(actual_text.split())
    if not claimed_clean:
        return True
    if claimed_clean in actual_clean:
        return True
    claimed_tokens = _normalize_tokens(claimed_snippet)
    actual_tokens = _normalize_tokens(actual_text)
    if not claimed_tokens:
        return True
    overlap = len(claimed_tokens & actual_tokens) / len(claimed_tokens)
    return overlap >= 0.45


def verify_citations_against_files(
    proposed_citations: list[dict[str, Any]],
    file_contents_by_path: dict[str, list[str]],
    retrieved_chunks_count: int,
    llm_flagged_insufficient: bool = False,
    llm_uncertainty_reason: str | None = None,
) -> VerificationReport:
    """Deterministically verify file existence, line ranges, and snippet overlap."""
    valid: list[Citation] = []
    rejected: list[Citation] = []

    for raw in proposed_citations:
        if not isinstance(raw, dict):
            continue
        file_path = str(raw.get("file_path", "")).strip().lstrip("./").replace("\\", "/")
        claim = str(raw.get("claim", "")).strip() or "Referenced source code"
        claimed_snippet = str(raw.get("snippet", "")).strip()

        try:
            start_line = int(raw.get("start_line", 0))
            end_line = int(raw.get("end_line", 0))
        except (TypeError, ValueError):
            rejected.append(
                Citation(
                    file_path=file_path or "<unknown>",
                    start_line=0,
                    end_line=0,
                    snippet=claimed_snippet,
                    claim=claim,
                    verified=False,
                    verification_note="Invalid non-integer line numbers.",
                )
            )
            continue

        lines = file_contents_by_path.get(file_path)
        if lines is None:
            rejected.append(
                Citation(
                    file_path=file_path or "<unknown>",
                    start_line=start_line,
                    end_line=end_line,
                    snippet=claimed_snippet,
                    claim=claim,
                    verified=False,
                    verification_note="Cited file path does not exist in indexed repository.",
                )
            )
            continue

        total_lines = len(lines)
        if start_line < 1 or end_line < start_line or end_line > total_lines:
            rejected.append(
                Citation(
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    snippet=claimed_snippet,
                    claim=claim,
                    verified=False,
                    verification_note=(
                        f"Line range {start_line}-{end_line} is out of bounds for file "
                        f"(1-{total_lines})."
                    ),
                )
            )
            continue

        actual_slice = "\n".join(lines[start_line - 1 : end_line])
        if claimed_snippet and not _snippet_matches_lines(claimed_snippet, actual_slice):
            rejected.append(
                Citation(
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    snippet=claimed_snippet,
                    claim=claim,
                    verified=False,
                    verification_note="Claimed snippet did not match actual source lines at cited range.",
                )
            )
            continue

        # Limit stored snippet to a clean bounded excerpt of the verified lines
        excerpt_lines = lines[start_line - 1 : min(end_line, start_line + 24)]
        valid.append(
            Citation(
                file_path=file_path,
                start_line=start_line,
                end_line=end_line,
                snippet="\n".join(excerpt_lines),
                claim=claim,
                verified=True,
                verification_note=(
                    "File path, line range, and source overlap verified deterministically; "
                    "semantic claim entailment is not automatically proven."
                ),
            )
        )

    # Qualitative evidence sufficiency assessment
    if retrieved_chunks_count == 0 or llm_flagged_insufficient or (not valid and rejected):
        evidence_label: EvidenceLabel = "insufficient_evidence"
    elif valid and not rejected:
        evidence_label = "strong_evidence"
    elif valid:
        evidence_label = "partial_evidence"
    else:
        evidence_label = "insufficient_evidence"

    notices: list[str] = []
    if llm_uncertainty_reason:
        notices.append(llm_uncertainty_reason)
    if rejected:
        notices.append(
            f"{len(rejected)} citation(s) failed deterministic file/line verification and were removed."
        )
    if evidence_label == "insufficient_evidence" and not notices:
        notices.append(
            "Available retrieved evidence is insufficient to confirm a complete answer."
        )

    uncertainty_notice = " ".join(notices) if notices else None

    return VerificationReport(
        valid_citations=valid,
        rejected_citations=rejected,
        evidence_label=evidence_label,
        uncertainty_notice=uncertainty_notice,
        checks_summary={
            "valid_count": len(valid),
            "rejected_count": len(rejected),
            "retrieved_chunks_count": retrieved_chunks_count,
            "llm_flagged_insufficient": llm_flagged_insufficient,
        },
    )


def load_file_lines_safely(
    repo_root: Path | None,
    candidate_paths: set[str],
    fallback_chunks: list[dict[str, Any]],
) -> dict[str, list[str]]:
    """Read actual repository file lines safely with traversal checks; fall back to stored chunk text."""
    result: dict[str, list[str]] = {}
    if repo_root and repo_root.exists():
        resolved_root = repo_root.resolve()
        for rel_path in candidate_paths:
            clean = rel_path.strip().lstrip("./").replace("\\", "/")
            if not clean or ".." in clean.split("/"):
                continue
            target = (resolved_root / clean).resolve()
            if not target.is_relative_to(resolved_root) or not target.is_file():
                continue
            try:
                result[clean] = target.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue

    # Ensure chunks from DB are still verifiable if workspace directory was cleaned
    for chunk in fallback_chunks:
        fp = str(chunk.get("file_path", "")).strip()
        if fp and fp not in result:
            end_line = int(chunk.get("end_line", 1))
            start_line = int(chunk.get("start_line", 1))
            chunk_lines = str(chunk.get("source_text", "")).splitlines()
            buf = [""] * max(end_line, start_line + len(chunk_lines) - 1)
            for idx, text in enumerate(chunk_lines):
                pos = start_line - 1 + idx
                if 0 <= pos < len(buf):
                    buf[pos] = text
            result[fp] = buf
    return result
