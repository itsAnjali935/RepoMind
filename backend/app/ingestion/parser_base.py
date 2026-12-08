"""Extensible language parser interface and registry."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.schemas import CallReference, SymbolInfo


@dataclass
class ParsedFileResult:
    language: str
    symbols: list[SymbolInfo] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    calls: list[CallReference] = field(default_factory=list)
    parse_warning: str | None = None


class LanguageParser(ABC):
    """Abstract base parser so additional languages (e.g. JS/TS) can be registered cleanly."""

    language: str

    @abstractmethod
    def parse(self, source: str, file_path: str) -> ParsedFileResult:
        """Extract symbols, imports, and call relationships from source text."""


class FallbackTextParser(LanguageParser):
    """Generic parser for Markdown, TOML, and plain text documents."""

    def __init__(self, language: str = "text") -> None:
        self.language = language

    def parse(self, source: str, file_path: str) -> ParsedFileResult:
        return ParsedFileResult(language=self.language)
