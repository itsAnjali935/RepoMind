"""Python AST parser extracting functions, classes, methods, imports, calls, and line ranges."""

import ast

from app.ingestion.parser_base import FallbackTextParser, LanguageParser, ParsedFileResult
from app.schemas import CallReference, SymbolInfo


def _format_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = [arg.arg for arg in node.args.posonlyargs + node.args.args]
    if node.args.vararg:
        args.append(f"*{node.args.vararg.arg}")
    args.extend(arg.arg for arg in node.args.kwonlyargs)
    if node.args.kwarg:
        args.append(f"**{node.args.kwarg.arg}")
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {node.name}({', '.join(args)})"


def _decorator_start_line(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> int:
    if getattr(node, "decorator_list", None):
        return min(dec.lineno for dec in node.decorator_list)
    return node.lineno


def _call_name(func_node: ast.AST) -> str | None:
    if isinstance(func_node, ast.Name):
        return func_node.id
    if isinstance(func_node, ast.Attribute):
        prefix = _call_name(func_node.value)
        if prefix:
            return f"{prefix}.{func_node.attr}"
        return func_node.attr
    return None


class _PythonSymbolVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.symbols: list[SymbolInfo] = []
        self.imports: list[str] = []
        self.calls: list[CallReference] = []
        self._scope_stack: list[str] = []
        self._class_stack: list[str] = []

    def _current_caller(self) -> str:
        return ".".join(self._scope_stack) if self._scope_stack else "<module>"

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append(alias.name)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        dots = "." * (node.level or 0)
        for alias in node.names:
            target = f"{dots}{module}.{alias.name}" if module else f"{dots}{alias.name}"
            self.imports.append(target)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        start_line = _decorator_start_line(node)
        end_line = node.end_lineno or node.lineno
        self.symbols.append(
            SymbolInfo(
                name=node.name,
                symbol_type="class",
                start_line=start_line,
                end_line=end_line,
                signature=f"class {node.name}",
                docstring=ast.get_docstring(node),
                parent=self._class_stack[-1] if self._class_stack else None,
            )
        )
        self._class_stack.append(node.name)
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()
        self._class_stack.pop()

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        start_line = _decorator_start_line(node)
        end_line = node.end_lineno or node.lineno
        in_class = bool(self._class_stack)
        if in_class:
            symbol_type = "method"
            parent = self._class_stack[-1]
        elif isinstance(node, ast.AsyncFunctionDef):
            symbol_type = "async_function"
            parent = None
        else:
            symbol_type = "function"
            parent = None

        self.symbols.append(
            SymbolInfo(
                name=node.name,
                symbol_type=symbol_type,
                start_line=start_line,
                end_line=end_line,
                signature=_format_signature(node),
                docstring=ast.get_docstring(node),
                parent=parent,
            )
        )
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node)

    def visit_Call(self, node: ast.Call) -> None:
        callee = _call_name(node.func)
        if callee:
            self.calls.append(
                CallReference(
                    caller=self._current_caller(),
                    callee=callee,
                    line=node.lineno,
                    relationship_type="statically_observed",
                )
            )
        self.generic_visit(node)


class PythonASTParser(LanguageParser):
    """Parse Python source files with ast without executing repository code."""

    language = "python"

    def parse(self, source: str, file_path: str) -> ParsedFileResult:
        try:
            tree = ast.parse(source, filename=file_path)
        except SyntaxError as exc:
            return ParsedFileResult(
                language=self.language,
                parse_warning=f"Python syntax error at line {exc.lineno}: {exc.msg}",
            )
        except ValueError as exc:
            return ParsedFileResult(
                language=self.language,
                parse_warning=f"Python AST parse failure: {exc}",
            )

        visitor = _PythonSymbolVisitor()
        visitor.visit(tree)
        # Deduplicate imports while preserving order
        seen_imports: set[str] = set()
        unique_imports: list[str] = []
        for imp in visitor.imports:
            if imp not in seen_imports:
                seen_imports.add(imp)
                unique_imports.append(imp)

        return ParsedFileResult(
            language=self.language,
            symbols=visitor.symbols,
            imports=unique_imports,
            calls=visitor.calls,
        )


def get_parser_for_language(language: str) -> LanguageParser:
    """Registry lookup allowing future parsers (e.g. JS/TS) to plug in cleanly."""
    if language == "python":
        return PythonASTParser()
    return FallbackTextParser(language=language)
