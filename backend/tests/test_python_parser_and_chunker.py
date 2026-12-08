"""Unit tests for file filtering, Python AST parsing, and line-accurate chunking."""

from pathlib import Path

from app.ingestion.chunker import chunk_source_file
from app.ingestion.file_filter import collect_indexable_files
from app.ingestion.python_parser import PythonASTParser, get_parser_for_language


def test_python_ast_parser_extracts_symbols_imports_calls_and_lines() -> None:
    source = '''import os
from pkg.sub import helper

@staticmethod
def top_func(a, b):
    """Add values."""
    return helper(a + b)

class Worker:
    async def run(self, item):
        return top_func(item, 1)
'''
    parser = PythonASTParser()
    result = parser.parse(source, "sample.py")

    assert result.parse_warning is None
    assert "os" in result.imports
    assert "pkg.sub.helper" in result.imports

    by_name = {s.name: s for s in result.symbols}
    assert by_name["top_func"].symbol_type == "function"
    assert by_name["top_func"].start_line == 4  # includes decorator
    assert by_name["top_func"].end_line == 7
    assert by_name["Worker"].symbol_type == "class"
    assert by_name["run"].symbol_type == "method"
    assert by_name["run"].parent == "Worker"

    callees = {(c.caller, c.callee) for c in result.calls}
    assert ("top_func", "helper") in callees
    assert ("Worker.run", "top_func") in callees


def test_python_ast_parser_handles_syntax_errors_gracefully() -> None:
    bad_source = "def broken(:\n    pass\n"
    parser = PythonASTParser()
    result = parser.parse(bad_source, "broken.py")
    assert result.parse_warning is not None
    assert result.symbols == []

    chunks = chunk_source_file(
        source=bad_source,
        file_path="broken.py",
        language="python",
        parsed=result,
        repository_id="r1",
        repository_url="https://github.com/a/b",
        commit_sha="abc123",
    )
    assert len(chunks) == 1
    assert chunks[0].start_line == 1
    assert chunks[0].end_line == 2


def test_file_filter_ignores_venv_node_modules_and_binaries(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "bad.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "pkg.py").write_text("x = 2\n", encoding="utf-8")
    (tmp_path / "image.bin").write_bytes(b"\x00\x01\x02\x03")

    res = collect_indexable_files(tmp_path)
    paths = [f.relative_path for f in res.included_files]
    assert paths == ["src/main.py"]
    assert res.skipped_count >= 1


def test_markdown_fallback_parser_and_chunker() -> None:
    parser = get_parser_for_language("markdown")
    parsed = parser.parse("# Title\n\nSome docs.\n", "README.md")
    chunks = chunk_source_file(
        source="# Title\n\nSome docs.\n",
        file_path="README.md",
        language="markdown",
        parsed=parsed,
        repository_id="r1",
        repository_url="https://github.com/a/b",
        commit_sha="abc123",
    )
    assert len(chunks) == 1
    assert chunks[0].language == "markdown"
    assert chunks[0].start_line == 1
