"""Source-line-accurate code chunker combining AST structure and sliding windows."""

import hashlib
from dataclasses import dataclass

from app.ingestion.parser_base import ParsedFileResult


@dataclass(frozen=True)
class CodeChunk:
    chunk_id: str
    repository_id: str
    repository_url: str
    commit_sha: str
    file_path: str
    language: str
    symbol_name: str
    symbol_type: str
    start_line: int
    end_line: int
    source_text: str


def build_chunk_id(
    repository_id: str,
    commit_sha: str,
    file_path: str,
    start_line: int,
    end_line: int,
    symbol_name: str,
) -> str:
    raw = f"{repository_id}:{commit_sha}:{file_path}:{start_line}:{end_line}:{symbol_name}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _slice_lines(lines: list[str], start_line: int, end_line: int) -> str:
    safe_start = max(1, start_line)
    safe_end = min(len(lines), end_line)
    return "\n".join(lines[safe_start - 1 : safe_end])


def _window_chunks(
    lines: list[str],
    repository_id: str,
    repository_url: str,
    commit_sha: str,
    file_path: str,
    language: str,
    symbol_name: str,
    symbol_type: str,
    start_line: int,
    end_line: int,
    window_size: int = 80,
    overlap: int = 15,
) -> list[CodeChunk]:
    chunks: list[CodeChunk] = []
    cursor = start_line
    step = max(1, window_size - overlap)
    part = 1
    while cursor <= end_line:
        win_end = min(end_line, cursor + window_size - 1)
        text = _slice_lines(lines, cursor, win_end)
        if text.strip():
            part_symbol = symbol_name if (cursor == start_line and win_end == end_line) else f"{symbol_name}#part{part}"
            chunks.append(
                CodeChunk(
                    chunk_id=build_chunk_id(
                        repository_id, commit_sha, file_path, cursor, win_end, part_symbol
                    ),
                    repository_id=repository_id,
                    repository_url=repository_url,
                    commit_sha=commit_sha,
                    file_path=file_path,
                    language=language,
                    symbol_name=part_symbol,
                    symbol_type=symbol_type,
                    start_line=cursor,
                    end_line=win_end,
                    source_text=text,
                )
            )
            part += 1
        if win_end >= end_line:
            break
        cursor += step
    return chunks


def chunk_source_file(
    source: str,
    file_path: str,
    language: str,
    parsed: ParsedFileResult,
    repository_id: str,
    repository_url: str,
    commit_sha: str,
    max_symbol_lines: int = 90,
) -> list[CodeChunk]:
    """Create line-accurate chunks from parsed AST symbols or fallback sliding windows."""
    lines = source.splitlines()
    if not lines:
        return []

    total_lines = len(lines)

    if language != "python" or not parsed.symbols:
        return _window_chunks(
            lines=lines,
            repository_id=repository_id,
            repository_url=repository_url,
            commit_sha=commit_sha,
            file_path=file_path,
            language=language,
            symbol_name=file_path.rsplit("/", 1)[-1],
            symbol_type="module",
            start_line=1,
            end_line=total_lines,
        )

    chunks: list[CodeChunk] = []

    # Top-level symbols (functions, async_functions, classes)
    top_level = [s for s in parsed.symbols if s.parent is None]
    top_level.sort(key=lambda s: s.start_line)

    # Module header before the first top-level class/function (imports, constants, module docstring)
    first_symbol_line = top_level[0].start_line if top_level else total_lines + 1
    if first_symbol_line > 1:
        header_end = first_symbol_line - 1
        header_text = _slice_lines(lines, 1, header_end)
        if header_text.strip():
            chunks.extend(
                _window_chunks(
                    lines=lines,
                    repository_id=repository_id,
                    repository_url=repository_url,
                    commit_sha=commit_sha,
                    file_path=file_path,
                    language=language,
                    symbol_name="<module_header>",
                    symbol_type="module",
                    start_line=1,
                    end_line=header_end,
                )
            )

    methods_by_class: dict[str, list] = {}
    for sym in parsed.symbols:
        if sym.parent is not None and sym.symbol_type == "method":
            methods_by_class.setdefault(sym.parent, []).append(sym)

    for sym in top_level:
        sym_len = sym.end_line - sym.start_line + 1
        if sym.symbol_type == "class":
            class_methods = sorted(
                methods_by_class.get(sym.name, []), key=lambda m: m.start_line
            )
            if sym_len <= max_symbol_lines or not class_methods:
                chunks.extend(
                    _window_chunks(
                        lines=lines,
                        repository_id=repository_id,
                        repository_url=repository_url,
                        commit_sha=commit_sha,
                        file_path=file_path,
                        language=language,
                        symbol_name=sym.name,
                        symbol_type="class",
                        start_line=sym.start_line,
                        end_line=sym.end_line,
                    )
                )
            else:
                # Emit class header (up to first method) + individual methods
                first_method_line = class_methods[0].start_line
                if first_method_line > sym.start_line:
                    header_text = _slice_lines(lines, sym.start_line, first_method_line - 1)
                    if header_text.strip():
                        chunks.append(
                            CodeChunk(
                                chunk_id=build_chunk_id(
                                    repository_id,
                                    commit_sha,
                                    file_path,
                                    sym.start_line,
                                    first_method_line - 1,
                                    sym.name,
                                ),
                                repository_id=repository_id,
                                repository_url=repository_url,
                                commit_sha=commit_sha,
                                file_path=file_path,
                                language=language,
                                symbol_name=sym.name,
                                symbol_type="class",
                                start_line=sym.start_line,
                                end_line=first_method_line - 1,
                                source_text=header_text,
                            )
                        )
                for method in class_methods:
                    qualified_name = f"{sym.name}.{method.name}"
                    chunks.extend(
                        _window_chunks(
                            lines=lines,
                            repository_id=repository_id,
                            repository_url=repository_url,
                            commit_sha=commit_sha,
                            file_path=file_path,
                            language=language,
                            symbol_name=qualified_name,
                            symbol_type="method",
                            start_line=method.start_line,
                            end_line=method.end_line,
                        )
                    )
        else:
            chunks.extend(
                _window_chunks(
                    lines=lines,
                    repository_id=repository_id,
                    repository_url=repository_url,
                    commit_sha=commit_sha,
                    file_path=file_path,
                    language=language,
                    symbol_name=sym.name,
                    symbol_type=sym.symbol_type,
                    start_line=sym.start_line,
                    end_line=sym.end_line,
                )
            )

    # Trailing module-level code (e.g. if __name__ == "__main__":)
    last_symbol_end = max(s.end_line for s in top_level) if top_level else 0
    if last_symbol_end < total_lines:
        trailer_text = _slice_lines(lines, last_symbol_end + 1, total_lines)
        if trailer_text.strip():
            chunks.extend(
                _window_chunks(
                    lines=lines,
                    repository_id=repository_id,
                    repository_url=repository_url,
                    commit_sha=commit_sha,
                    file_path=file_path,
                    language=language,
                    symbol_name="<module_footer>",
                    symbol_type="module",
                    start_line=last_symbol_end + 1,
                    end_line=total_lines,
                )
            )

    return chunks
