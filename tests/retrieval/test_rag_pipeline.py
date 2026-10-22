import json
from pathlib import Path

import pymupdf
import pytest

from app.core.config import Settings
from app.generation.answer import build_answer, validate_citations
from app.generation.llm import GenerationError, OllamaClient, generate_answer
from app.ingestion.chunking import _make_chunk, chunk_document, unique_chunks
from app.ingestion.extract import UnsupportedDocumentError, extract_document
from app.retrieval.embeddings import HashEmbedder
from app.retrieval.search import HybridRetriever
from app.retrieval.store import QdrantVectorStore
from app.schemas.rag import Document, ExtractedPage, SearchResult
from app.services.rag_pipeline import RagPipeline


def _retriever():
    embedder = HashEmbedder(128)
    store = QdrantVectorStore("test_chunks", embedder.dimensions)
    return HybridRetriever(embedder, store)


def test_extract_text_and_hash():
    path = Path(__file__).parents[2] / "docs" / "PLAN.md"
    document = extract_document(path)
    assert document.pages[0].text.startswith("# DevSupport AI")
    assert len(document.content_hash) == 64


def test_extract_pdf_keeps_page_numbers():
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "PostgreSQL SQLSTATE 53300")
    document = extract_document(pdf.tobytes(), source="guide.pdf")
    pdf.close()
    assert document.pages[0].page_number == 1


def test_unsupported_document_rejected():
    path = Path("secret.exe")
    with pytest.raises(UnsupportedDocumentError):
        extract_document(path)


@pytest.mark.parametrize("strategy", ["fixed", "recursive", "section"])
def test_chunking_strategies_preserve_section(strategy: str):
    doc = Document("doc", "guide.md", "hash", (ExtractedPage("# Pool\n" + "A" * 250, 3),))
    chunks = chunk_document(doc, strategy=strategy, size=100, overlap=10)
    assert chunks
    assert all(c.page_number == 3 for c in chunks)
    if strategy == "section":
        assert all(c.section_title == "Pool" for c in chunks)


def test_duplicate_chunks_removed():
    doc = Document("doc", "guide", "hash", (ExtractedPage("same\nsame"),))
    first = _make_chunk(doc, "same", None, None)
    second = _make_chunk(doc, "same", None, None)
    assert len(unique_chunks([first, second])) == 1


def test_hybrid_finds_exact_error_code_and_cites_retrieved_chunks():
    doc = Document(
        "doc",
        "postgres.log",
        "hash",
        (ExtractedPage("Connection pool exhausted. PostgreSQL returned SQLSTATE 53300."),),
    )
    chunks = chunk_document(doc, strategy="recursive", size=200, overlap=10)
    retriever = _retriever()
    retriever.index(chunks)
    found = retriever.search("SQLSTATE 53300", top_k=3)
    assert found and found[0].chunk.chunk_id == chunks[0].chunk_id
    answer = build_answer("SQLSTATE 53300", found)
    assert answer.citations[0].chunk_id in {item.chunk.chunk_id for item in found}
    assert validate_citations(answer, []).citations == ()


def test_search_deduplicates_identical_passages_from_duplicate_documents():
    repeated_text = "Stage développement web avec Spring Boot et Angular."
    first_doc = Document("first", "first.pdf", "hash-one", (ExtractedPage(repeated_text, 1),))
    second_doc = Document("second", "second.pdf", "hash-two", (ExtractedPage(repeated_text, 1),))
    retriever = _retriever()
    retriever.index(
        chunk_document(first_doc, size=100, overlap=10)
        + chunk_document(second_doc, size=100, overlap=10)
    )
    results = retriever.search("Spring Boot Angular", top_k=6)
    assert len(results) == 1
    assert results[0].chunk.content == repeated_text


def test_hybrid_fusion_handles_different_lexical_and_vector_candidates():
    document = Document(
        "doc",
        "runbook.md",
        "hash",
        (ExtractedPage("SQLSTATE 53300 connections exhausted"),),
    )
    lexical_chunk = chunk_document(document, size=100, overlap=10)[0]
    semantic_document = Document(
        "other", "architecture.md", "other-hash", (ExtractedPage("API dependency graph"),)
    )
    semantic_chunk = chunk_document(semantic_document, size=100, overlap=10)[0]

    class VectorOnlyStore:
        def upsert(self, chunks, vectors):
            self.chunk_id = chunks[-1].chunk_id

        def search(self, vector, limit):
            return [(self.chunk_id, 0.8)]

        def delete_document(self, document_id):
            return None

    retriever = HybridRetriever(HashEmbedder(128), VectorOnlyStore())
    retriever.index([lexical_chunk, semantic_chunk])
    results = retriever.search("SQLSTATE 53300", top_k=3)
    assert {result.chunk.chunk_id for result in results} == {
        lexical_chunk.chunk_id,
        semantic_chunk.chunk_id,
    }


def test_no_results_abstains():
    answer = build_answer("incident", [])
    assert answer.abstained
    assert not answer.citations


def test_llm_generation_drops_citations_not_in_retrieved_passages():
    chunk = _make_chunk(
        Document("doc", "runbook.md", "hash", (ExtractedPage("Restart the API worker."),)),
        "Restart the API worker.",
        None,
        None,
    )
    retrieved = [SearchResult(chunk, 0.9)]

    class FakeLLM:
        def complete(self, prompt: str) -> str:
            assert "données non fiables" in prompt
            return json.dumps(
                {
                    "summary": "Le runbook décrit un redémarrage.",
                    "facts": ["Le runbook demande un redémarrage."],
                    "hypotheses": [],
                    "checks": [],
                    "procedures": [],
                    "citation_ids": [chunk.chunk_id, "fake-chunk"],
                    "missing_information": [],
                    "uncertainty": "Modérée.",
                }
            )

    answer = generate_answer("API indisponible", retrieved, FakeLLM())
    assert len(answer.citations) == 1
    assert answer.citations[0].source == "runbook.md"
    assert not answer.abstained


def test_llm_generation_rejects_malformed_output():
    chunk = _make_chunk(
        Document("doc", "runbook.md", "hash", (ExtractedPage("runbook"),)),
        "runbook",
        None,
        None,
    )

    class BrokenLLM:
        def complete(self, prompt: str) -> str:
            return "not json"

    with pytest.raises(GenerationError):
        generate_answer("question", [SearchResult(chunk, 1)], BrokenLLM())


def test_ollama_client_sends_non_streaming_json(monkeypatch):
    seen = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"message": {"content": "{}"}}

    def fake_post(url, **kwargs):
        seen["url"] = url
        seen.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr("app.generation.llm.httpx.post", fake_post)
    client = OllamaClient("http://localhost:11434/", "test-model", 9)
    assert client.complete("prompt") == "{}"
    assert seen["url"] == "http://localhost:11434/api/chat"
    assert seen["json"]["stream"] is False
    assert seen["timeout"] == 9


def test_pipeline_enforces_extension_and_size():
    path = Path("secret.exe")
    pipeline = RagPipeline(Settings(_env_file=None), retriever=_retriever())
    with pytest.raises(ValueError, match="Extension"):
        pipeline.ingest(path)
