"""Façade d'ingestion et de recherche du MVP."""

import logging
from pathlib import Path

from app.core.config import Settings
from app.generation.answer import build_answer
from app.generation.llm import GenerationError, OllamaClient, generate_answer
from app.ingestion.chunking import chunk_document, unique_chunks
from app.ingestion.extract import extract_document
from app.retrieval.embeddings import HashEmbedder
from app.retrieval.search import HybridRetriever
from app.retrieval.store import QdrantVectorStore
from app.schemas.rag import DiagnosticAnswer

logger = logging.getLogger(__name__)


class RagPipeline:
    def __init__(self, settings: Settings, *, retriever: HybridRetriever | None = None):
        self.settings = settings
        if retriever is None:
            embedder = HashEmbedder()
            store = QdrantVectorStore(
                settings.qdrant_collection, embedder.dimensions, url=settings.qdrant_url
            )
            retriever = HybridRetriever(embedder, store, alpha=settings.hybrid_alpha)
        self.retriever = retriever
        self.llm = (
            OllamaClient(
                settings.ollama_base_url,
                settings.llm_model,
                settings.llm_timeout_seconds,
                settings.ollama_api_key,
            )
            if settings.llm_provider == "ollama"
            else None
        )

    def ingest(self, path: str | Path) -> int:
        path = Path(path)
        if path.suffix.lower().lstrip(".") not in self.settings.allowed_extension_set:
            raise ValueError("Extension non autorisée par la configuration")
        if path.stat().st_size > self.settings.max_upload_bytes:
            raise ValueError("Fichier supérieur à la taille maximale configurée")
        document = extract_document(path, document_id=path.stem)
        chunks = unique_chunks(
            chunk_document(
                document,
                strategy=self.settings.chunk_strategy,
                size=self.settings.chunk_size,
                overlap=self.settings.chunk_overlap,
            )
        )
        self.retriever.index(chunks)
        return len(chunks)

    def ask(self, query: str) -> DiagnosticAnswer:
        results = self.retriever.search(
            query, top_k=self.settings.retrieval_top_k, threshold=self.settings.relevance_threshold
        )
        if not self.llm:
            return build_answer(query, results)
        try:
            return generate_answer(query, results, self.llm)
        except GenerationError as exc:
            # Garder les sources récupérées et ne pas inventer de diagnostic en cas de panne.
            logger.warning(
                "Échec de génération via le fournisseur LLM : %s",
                exc.__cause__ or exc,
                exc_info=True,
            )
            answer = build_answer(query, results)
            return DiagnosticAnswer(
                answer.summary,
                answer.facts,
                (),
                answer.checks,
                answer.procedures,
                answer.citations,
                answer.missing_information,
                "Élevée : Ollama est indisponible ou sa réponse n'était pas exploitable; "
                "aucune cause n'est confirmée.",
                answer.abstained,
            )
