"""Types partagés du pipeline RAG."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class ExtractedPage:
    text: str
    page_number: int | None = None


@dataclass(frozen=True)
class Document:
    document_id: str
    source: str
    content_hash: str
    pages: tuple[ExtractedPage, ...]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Chunk:
    document_id: str
    chunk_id: str
    source: str
    content: str
    content_hash: str
    page_number: int | None = None
    section_title: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SearchResult:
    chunk: Chunk
    score: float
    lexical_score: float = 0.0
    vector_score: float = 0.0


@dataclass(frozen=True)
class Citation:
    chunk_id: str
    source: str
    page_number: int | None
    excerpt: str


@dataclass(frozen=True)
class DiagnosticAnswer:
    summary: str
    facts: tuple[str, ...]
    hypotheses: tuple[str, ...]
    checks: tuple[str, ...]
    procedures: tuple[str, ...]
    citations: tuple[Citation, ...]
    missing_information: tuple[str, ...]
    uncertainty: str
    abstained: bool = False
