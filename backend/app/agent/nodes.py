"""LangGraph investigation nodes and conditional routing."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agent.prompts import (
    SYSTEM_PROMPT,
    build_investigation_user_prompt,
    build_qa_user_prompt,
)
from app.agent.state import InvestigationState, RequestType
from app.agent.verifier import load_file_lines_safely, verify_citations_against_files
from app.config import Settings
from app.exceptions import DependencyUnavailableError
from app.retrieval.hybrid_search import HybridRetriever
from app.services.llm_provider import LLMProvider

_TRACE_FILE_RE = re.compile(r'File\s+"([^"]+)",\s+line\s+(\d+)(?:,\s+in\s+([A-Za-z_][A-Za-z0-9_]*))?')
_EXCEPTION_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception|Warning))\s*:\s*(.+)")
_SYMBOL_MENTION_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_.]*)`|([A-Za-z_][A-Za-z0-9_]*\(\))")


@dataclass
class RepoFileSnapshot:
    repo_root: Path | None
    indexed_files: dict[str, dict[str, Any]]  # file_path -> {imports, calls, symbols, line_count}


@dataclass
class AgentDependencies:
    retriever: HybridRetriever
    llm_provider: LLMProvider
    settings: Settings
    load_repo_snapshot: Callable[[str], RepoFileSnapshot]


def _extract_trace_hints(text: str) -> tuple[list[str], list[str]]:
    files: list[str] = []
    symbols: list[str] = []
    for match in _TRACE_FILE_RE.finditer(text):
        raw_path = match.group(1).replace("\\", "/")
        # Keep tail segments for matching relative repo paths
        files.append(raw_path.rsplit("/", 1)[-1])
        if match.group(3):
            symbols.append(match.group(3))
    for match in _EXCEPTION_RE.finditer(text):
        symbols.append(match.group(1))
    for match in _SYMBOL_MENTION_RE.finditer(text):
        sym = (match.group(1) or match.group(2) or "").rstrip("()")
        if sym and len(sym) > 2:
            symbols.append(sym)
    return list(dict.fromkeys(files)), list(dict.fromkeys(symbols))


def _classify_query_heuristic(query: str, stack_trace: str | None) -> RequestType:
    combined = f"{query}\n{stack_trace or ''}".lower()
    if stack_trace and stack_trace.strip():
        return "bug_investigation"
    bug_terms = (
        "traceback",
        "stack trace",
        "exception",
        "bug",
        "crash",
        "fails",
        "failure",
        "error",
        "why might",
        "root cause",
        "broken",
    )
    if any(t in combined for t in bug_terms):
        return "bug_investigation"
    dep_terms = ("which functions call", "who calls", "callers", "callees", "depends on", "affected if", "impact")
    if any(t in combined for t in dep_terms):
        return "dependency"
    arch_terms = ("architecture", "lifecycle", "end-to-end", "how do", "overview", "components", "flow")
    if any(t in combined for t in arch_terms):
        return "architecture"
    return "general_code"


def _parse_json_response(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    # Attempt extracting outermost JSON object
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {"answer": raw_text, "citations": [], "insufficient_evidence": False}


def make_agent_nodes(deps: AgentDependencies) -> dict[str, Callable[[InvestigationState], dict[str, Any]]]:
    """Create LangGraph node functions bound to injected dependencies."""

    def classify_request(state: InvestigationState) -> dict[str, Any]:
        query = state["user_query"]
        stack_trace = state.get("stack_trace")
        req_type = _classify_query_heuristic(query, stack_trace)
        files, symbols = _extract_trace_hints(f"{query}\n{stack_trace or ''}")
        steps = list(state.get("investigation_steps", []))
        steps.append(
            {
                "step": "classify_request",
                "status": "completed",
                "summary": f"Classified request as '{req_type}' with {len(symbols)} extracted symbol hint(s).",
                "metadata": {"request_type": req_type, "extracted_symbols": symbols[:10], "extracted_files": files[:10]},
            }
        )
        return {
            "request_type": req_type,
            "extracted_files": files,
            "extracted_symbols": symbols,
            "retry_count": state.get("retry_count", 0),
            "search_queries": list(state.get("search_queries", [])),
            "investigation_steps": steps,
            "llm_available": True,
        }

    def retrieve_code(state: InvestigationState) -> dict[str, Any]:
        attempt = state.get("retry_count", 0) + 1
        base_query = state["user_query"]
        stack_trace = state.get("stack_trace") or ""
        extracted_symbols = state.get("extracted_symbols", [])
        extracted_files = state.get("extracted_files", [])

        if attempt == 1:
            search_query = f"{base_query} {' '.join(extracted_symbols[:6])} {' '.join(extracted_files[:4])}".strip()
            if stack_trace:
                search_query = f"{search_query} {stack_trace[:600]}".strip()
        else:
            # Refined broader query on retry using dependency callees/imports and symbols
            dep_terms = [
                edge.get("callee", "")
                for edge in state.get("dependency_edges", [])[:6]
                if edge.get("callee")
            ]
            search_query = f"{base_query} {' '.join(extracted_symbols)} {' '.join(dep_terms)}".strip()

        top_k = state.get("top_k") or deps.settings.retrieval_top_k
        hybrid_result = deps.retriever.retrieve(
            query=search_query,
            repository_id=state["repository_id"],
            commit_sha=state.get("commit_sha") or None,
            top_k=top_k,
            dense_top_k=deps.settings.dense_top_k,
            bm25_top_k=deps.settings.bm25_top_k,
            rrf_k=deps.settings.rrf_k,
        )

        # Merge with prior chunks on retry without duplicating chunk_ids
        existing = {c["chunk_id"]: c for c in state.get("retrieved_chunks", [])}
        for hit in hybrid_result.results:
            existing[hit.chunk_id] = hit.model_dump()
        merged_chunks = sorted(existing.values(), key=lambda c: c["rrf_score"], reverse=True)[:top_k]

        queries = list(state.get("search_queries", []))
        queries.append(search_query)

        steps = list(state.get("investigation_steps", []))
        steps.append(
            {
                "step": f"retrieve_code (attempt {attempt})",
                "status": "warning" if hybrid_result.warnings else "completed",
                "summary": (
                    f"Retrieved {len(merged_chunks)} chunk(s) "
                    f"(dense={'on' if hybrid_result.dense_used else 'off'}, "
                    f"bm25={'on' if hybrid_result.bm25_used else 'off'})."
                ),
                "metadata": {
                    "attempt": attempt,
                    "chunk_count": len(merged_chunks),
                    "warnings": hybrid_result.warnings,
                },
            }
        )
        return {
            "search_queries": queries,
            "retrieved_chunks": merged_chunks,
            "retrieval_warnings": hybrid_result.warnings,
            "retry_count": attempt,
            "investigation_steps": steps,
        }

    def analyze_dependencies(state: InvestigationState) -> dict[str, Any]:
        snapshot = deps.load_repo_snapshot(state["repository_id"])
        retrieved_files = {c["file_path"] for c in state.get("retrieved_chunks", [])}
        target_symbols = {
            c["symbol_name"].split(".")[-1]
            for c in state.get("retrieved_chunks", [])
            if c.get("symbol_name") and not c["symbol_name"].startswith("<")
        }
        target_symbols.update(state.get("extracted_symbols", []))

        edges: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str, int]] = set()

        for file_path, info in snapshot.indexed_files.items():
            for call in info.get("calls", []):
                caller = str(call.get("caller", "<module>"))
                callee = str(call.get("callee", ""))
                line = int(call.get("line", 0))
                callee_short = callee.split(".")[-1]
                is_relevant = (
                    file_path in retrieved_files
                    or callee_short in target_symbols
                    or caller.split(".")[-1] in target_symbols
                )
                if not is_relevant:
                    continue
                key = (file_path, caller, callee, line)
                if key in seen:
                    continue
                seen.add(key)
                edges.append(
                    {
                        "source_file": file_path,
                        "caller": caller,
                        "callee": callee,
                        "line": line,
                        "relationship_type": "statically_observed",
                    }
                )

        # Infer import-level file links when direct call edges are sparse
        for fp in retrieved_files:
            info = snapshot.indexed_files.get(fp, {})
            for imp in info.get("imports", [])[:8]:
                edges.append(
                    {
                        "source_file": fp,
                        "caller": fp,
                        "callee": imp,
                        "line": 1,
                        "relationship_type": "inferred",
                    }
                )

        steps = list(state.get("investigation_steps", []))
        static_count = sum(1 for e in edges if e["relationship_type"] == "statically_observed")
        inferred_count = sum(1 for e in edges if e["relationship_type"] == "inferred")
        steps.append(
            {
                "step": "analyze_dependencies",
                "status": "completed",
                "summary": (
                    f"Identified {static_count} statically observed call(s) and "
                    f"{inferred_count} import-level inferred relationship(s)."
                ),
                "metadata": {"static_edges": static_count, "inferred_edges": inferred_count},
            }
        )
        return {
            "dependency_edges": edges[:30],
            "investigation_steps": steps,
        }

    def formulate_hypotheses(state: InvestigationState) -> dict[str, Any]:
        req_type = state.get("request_type", "general_code")
        chunks = state.get("retrieved_chunks", [])
        extracted_files = state.get("extracted_files", [])
        extracted_symbols = state.get("extracted_symbols", [])
        prelim: list[dict[str, Any]] = []

        if req_type == "bug_investigation":
            matched_files = [
                c["file_path"]
                for c in chunks
                if any(hint in c["file_path"] for hint in extracted_files)
            ]
            if matched_files:
                prelim.append(
                    {
                        "title": "Stack-trace file match in indexed repository",
                        "explanation": (
                            f"Code was retrieved from stack-trace referenced file(s): "
                            f"{', '.join(dict.fromkeys(matched_files))}."
                        ),
                        "status": "confirmed_finding",
                        "supporting_files": list(dict.fromkeys(matched_files)),
                    }
                )
            elif chunks:
                prelim.append(
                    {
                        "title": "Lexical/semantic match without exact stack-trace path match",
                        "explanation": (
                            "No exact stack-trace file path matched directly; investigating "
                            "nearest retrieved symbols: "
                            + ", ".join(c["symbol_name"] for c in chunks[:4])
                        ),
                        "status": "inferred_hypothesis",
                        "supporting_files": list(dict.fromkeys(c["file_path"] for c in chunks[:4])),
                    }
                )
            if extracted_symbols and not chunks:
                prelim.append(
                    {
                        "title": "Unresolved symbols in indexed scope",
                        "explanation": f"Could not locate {', '.join(extracted_symbols[:5])} in indexed files.",
                        "status": "inferred_hypothesis",
                        "supporting_files": [],
                    }
                )

        steps = list(state.get("investigation_steps", []))
        steps.append(
            {
                "step": "formulate_hypotheses",
                "status": "completed" if req_type == "bug_investigation" else "skipped",
                "summary": (
                    f"Prepared {len(prelim)} grounded investigation lead(s)."
                    if req_type == "bug_investigation"
                    else "Skipped hypothesis formulation for non-bug query."
                ),
                "metadata": {"lead_count": len(prelim)},
            }
        )
        return {
            "hypotheses": prelim,
            "investigation_steps": steps,
        }

    def generate_answer(state: InvestigationState) -> dict[str, Any]:
        chunks = state.get("retrieved_chunks", [])
        steps = list(state.get("investigation_steps", []))
        req_type = state.get("request_type", "general_code")

        if not chunks:
            steps.append(
                {
                    "step": "generate_answer",
                    "status": "warning",
                    "summary": "No relevant code chunks retrieved; skipping LLM synthesis to avoid fabrication.",
                    "metadata": {},
                }
            )
            return {
                "final_answer": (
                    "Insufficient evidence: no matching code chunks were retrieved from the "
                    "indexed repository for this query."
                ),
                "root_cause_summary": (
                    "Insufficient evidence to determine a root cause because no matching source "
                    "files or symbols were retrieved."
                )
                if req_type == "bug_investigation"
                else None,
                "confirmed_findings": [],
                "hypotheses": state.get("hypotheses", []),
                "diagnostic_steps": [
                    "Verify the repository finished indexing and includes the relevant Python files.",
                    "Include exact function names, module paths, or error lines in your query.",
                ],
                "proposed_citations": [],
                "llm_flagged_insufficient": True,
                "uncertainty_notice": "No relevant code chunks matched the query in the indexed repository.",
                "llm_available": True,
                "investigation_steps": steps,
            }

        if req_type == "bug_investigation":
            user_prompt = build_investigation_user_prompt(
                bug_description=state["user_query"],
                stack_trace=state.get("stack_trace"),
                commit_sha=state.get("commit_sha", "unknown"),
                retrieved_chunks=chunks,
                dependency_edges=state.get("dependency_edges", []),
                preliminary_hypotheses=state.get("hypotheses", []),
            )
        else:
            user_prompt = build_qa_user_prompt(
                question=state["user_query"],
                request_type=req_type,
                commit_sha=state.get("commit_sha", "unknown"),
                retrieved_chunks=chunks,
                dependency_edges=state.get("dependency_edges", []),
            )

        try:
            raw_output = deps.llm_provider.generate(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                format_json=True,
            )
        except DependencyUnavailableError as exc:
            steps.append(
                {
                    "step": "generate_answer",
                    "status": "failed",
                    "summary": f"Local LLM unavailable: {exc.message}",
                    "metadata": {"model": deps.llm_provider.model_name},
                }
            )
            fallback_citations = [
                {
                    "file_path": c["file_path"],
                    "start_line": c["start_line"],
                    "end_line": c["end_line"],
                    "snippet": c["source_text"],
                    "claim": f"Retrieved candidate snippet for symbol `{c['symbol_name']}`",
                }
                for c in chunks[:3]
            ]
            return {
                "final_answer": (
                    f"### Local LLM Unavailable\n\n{exc.message}\n\n"
                    "Hybrid retrieval still located candidate code snippets (listed in Evidence) "
                    "that you can inspect directly."
                ),
                "root_cause_summary": f"LLM synthesis could not run: {exc.message}",
                "confirmed_findings": [],
                "hypotheses": state.get("hypotheses", []),
                "diagnostic_steps": [
                    f"Start Ollama locally and ensure `{deps.llm_provider.model_name}` is pulled (`ollama pull {deps.llm_provider.model_name}`).",
                    "Inspect the retrieved candidate snippets in the Evidence panel.",
                ],
                "proposed_citations": fallback_citations,
                "llm_available": False,
                "llm_flagged_insufficient": True,
                "uncertainty_notice": exc.message,
                "error_message": exc.message,
                "investigation_steps": steps,
            }

        parsed = _parse_json_response(raw_output)
        steps.append(
            {
                "step": "generate_answer",
                "status": "completed",
                "summary": f"Generated structured response using model '{deps.llm_provider.model_name}'.",
                "metadata": {"model": deps.llm_provider.model_name},
            }
        )
        return {
            "final_answer": str(parsed.get("answer") or parsed.get("root_cause_summary") or raw_output),
            "root_cause_summary": parsed.get("root_cause_summary"),
            "confirmed_findings": [str(x) for x in parsed.get("confirmed_findings", []) if x],
            "hypotheses": parsed.get("hypotheses") or state.get("hypotheses", []),
            "diagnostic_steps": [str(x) for x in parsed.get("diagnostic_steps", []) if x],
            "proposed_citations": parsed.get("citations", []),
            "llm_flagged_insufficient": bool(parsed.get("insufficient_evidence", False)),
            "uncertainty_notice": parsed.get("uncertainty_reason"),
            "llm_available": True,
            "investigation_steps": steps,
        }

    def verify_evidence(state: InvestigationState) -> dict[str, Any]:
        snapshot = deps.load_repo_snapshot(state["repository_id"])
        proposed = state.get("proposed_citations", [])
        candidate_paths = {
            str(c.get("file_path", "")).strip().lstrip("./").replace("\\", "/")
            for c in proposed
            if isinstance(c, dict) and c.get("file_path")
        }
        candidate_paths.update(c["file_path"] for c in state.get("retrieved_chunks", []))

        file_lines = load_file_lines_safely(
            repo_root=snapshot.repo_root,
            candidate_paths=candidate_paths,
            fallback_chunks=state.get("retrieved_chunks", []),
        )

        report = verify_citations_against_files(
            proposed_citations=proposed,
            file_contents_by_path=file_lines,
            retrieved_chunks_count=len(state.get("retrieved_chunks", [])),
            llm_flagged_insufficient=bool(state.get("llm_flagged_insufficient", False)),
            llm_uncertainty_reason=state.get("uncertainty_notice"),
        )

        steps = list(state.get("investigation_steps", []))
        steps.append(
            {
                "step": "verify_evidence",
                "status": "warning" if report.rejected_citations or report.evidence_label == "insufficient_evidence" else "completed",
                "summary": (
                    f"Verified {len(report.valid_citations)} citation(s), "
                    f"rejected {len(report.rejected_citations)}; label={report.evidence_label}."
                ),
                "metadata": report.checks_summary,
            }
        )

        return {
            "evidence": [c.model_dump() for c in report.valid_citations],
            "rejected_citations": [c.model_dump() for c in report.rejected_citations],
            "evidence_label": report.evidence_label,
            "uncertainty_notice": report.uncertainty_notice,
            "verification_results": report.checks_summary,
            "investigation_steps": steps,
            "status": "completed",
        }

    def route_after_verification(state: InvestigationState) -> str:
        if not state.get("llm_available", True):
            return "finish"
        label = state.get("evidence_label", "insufficient_evidence")
        retry_count = state.get("retry_count", 0)
        if label == "insufficient_evidence" and retry_count < deps.settings.agent_max_retrieval_attempts:
            return "retry_retrieve"
        return "finish"

    return {
        "classify_request": classify_request,
        "retrieve_code": retrieve_code,
        "analyze_dependencies": analyze_dependencies,
        "formulate_hypotheses": formulate_hypotheses,
        "generate_answer": generate_answer,
        "verify_evidence": verify_evidence,
        "route_after_verification": route_after_verification,
    }
