"""Stratégies de découpage conservant les repères documentaires."""

import hashlib
import re
from dataclasses import replace

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.schemas.rag import Chunk, Document


def _make_chunk(document: Document, text: str, page: int | None, section: str | None) -> Chunk:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    chunk_id = hashlib.sha256(f"{document.document_id}:{digest}".encode()).hexdigest()[:32]
    return Chunk(document.document_id, chunk_id, document.source, text, digest, page, section)


def chunk_document(
    document: Document, *, strategy: str = "recursive", size: int = 800, overlap: int = 100
) -> list[Chunk]:
    if size < 1 or overlap < 0 or overlap >= size:
        raise ValueError("size doit être positif et overlap compris entre 0 et size exclu")
    output: list[Chunk] = []
    splitter = RecursiveCharacterTextSplitter(chunk_size=size, chunk_overlap=overlap)
    for page in document.pages:
        if not page.text.strip():
            continue
        texts: list[str] = []
        sections: list[str | None] = []
        if strategy == "fixed":
            step = size - overlap
            texts = [page.text[i : i + size] for i in range(0, len(page.text), step)]
            sections = [None] * len(texts)
        elif strategy == "recursive":
            texts = splitter.split_text(page.text)
            sections = [None] * len(texts)
        elif strategy == "section":
            pieces = re.split(r"(?m)(?=^#{1,6}\s+)", page.text)
            for piece in pieces:
                if not piece.strip():
                    continue
                heading = re.match(r"(?m)^#{1,6}\s+(.+)$", piece)
                title = heading.group(1).strip() if heading else None
                for text in splitter.split_text(piece):
                    texts.append(text)
                    sections.append(title)
        else:
            raise ValueError(f"Stratégie inconnue : {strategy}")
        output.extend(
            _make_chunk(document, text, page.page_number, section)
            for text, section in zip(texts, sections, strict=True)
            if text.strip()
        )
    # Inclure la stratégie dans les métadonnées facilite l'inspection des résultats.
    return [
        replace(chunk, metadata={**chunk.metadata, "chunk_strategy": strategy}) for chunk in output
    ]


def unique_chunks(chunks: list[Chunk]) -> list[Chunk]:
    """Élimine les contenus répétés en conservant le premier repère source."""
    seen: set[str] = set()
    result = []
    for chunk in chunks:
        if chunk.content_hash not in seen:
            seen.add(chunk.content_hash)
            result.append(chunk)
    return result
