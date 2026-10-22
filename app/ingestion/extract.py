"""Extraction des formats documentaires pris en charge."""

import hashlib
from pathlib import Path

import pymupdf

from app.schemas.rag import Document, ExtractedPage


class UnsupportedDocumentError(ValueError):
    """Le format du document n'est pas pris en charge."""


def extract_document(
    path: str | Path | bytes, *, document_id: str | None = None, source: str | None = None
) -> Document:
    file_path = Path(source or "document.pdf") if isinstance(path, bytes) else Path(path)
    suffix = file_path.suffix.lower()
    if suffix not in {".pdf", ".md", ".txt", ".log"}:
        raise UnsupportedDocumentError(f"Extension non prise en charge : {suffix or '(aucune)'}")
    if suffix == ".pdf":
        if isinstance(path, bytes):
            opened = pymupdf.open(stream=path, filetype="pdf")
        else:
            opened = pymupdf.open(file_path)
        with opened as pdf:
            pages = tuple(
                ExtractedPage(page.get_text(), index + 1) for index, page in enumerate(pdf)
            )
    else:
        text = file_path.read_text(encoding="utf-8", errors="replace")
        pages = (ExtractedPage(text),)
    raw = "\n".join(page.text for page in pages).encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return Document(document_id or digest[:32], file_path.name, digest, pages)
