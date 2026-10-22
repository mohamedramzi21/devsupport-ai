"""Recherche lexicale, vectorielle et fusion RRF."""

import re

from rank_bm25 import BM25Plus

from app.retrieval.interfaces import Embedder
from app.retrieval.store import QdrantVectorStore
from app.schemas.rag import Chunk, SearchResult


def tokenize(text: str) -> list[str]:
    return re.findall(r"[\w.-]+", text.lower())


class HybridRetriever:
    def __init__(self, embedder: Embedder, vector_store: QdrantVectorStore, *, alpha: float = 0.5):
        if not 0 <= alpha <= 1:
            raise ValueError("alpha doit être entre 0 et 1")
        self.embedder, self.vector_store, self.alpha = embedder, vector_store, alpha
        self.chunks: dict[str, Chunk] = {}
        self.bm25: BM25Plus | None = None
        self._ordered: list[Chunk] = []

    def index(self, chunks: list[Chunk]) -> None:
        for chunk in chunks:
            self.chunks[chunk.chunk_id] = chunk
        self._ordered = list(self.chunks.values())
        self.bm25 = (
            BM25Plus([tokenize(chunk.content) for chunk in self._ordered])
            if self._ordered
            else None
        )
        vectors = self.embedder.embed_documents([chunk.content for chunk in chunks])
        self.vector_store.upsert(chunks, vectors)

    def search(self, query: str, *, top_k: int = 6, threshold: float = 0.0) -> list[SearchResult]:
        if top_k < 1:
            return []
        lexical_scores: dict[str, float] = {}
        if self.bm25 and self._ordered:
            scores = self.bm25.get_scores(tokenize(query))
            lexical_scores = {
                c.chunk_id: float(s)
                for c, s in zip(self._ordered, scores, strict=True)
                if set(tokenize(query)) & set(tokenize(c.content))
            }
        vector_hits = self.vector_store.search(self.embedder.embed_query(query), top_k * 3)
        vector_hits = [(key, score) for key, score in vector_hits if score > threshold]
        vector_scores = dict(vector_hits)
        lex_rank = {
            key: rank
            for rank, (key, _) in enumerate(
                sorted(lexical_scores.items(), key=lambda item: item[1], reverse=True), start=1
            )
        }
        vec_rank = {key: rank for rank, (key, _) in enumerate(vector_hits, start=1)}
        candidates = set(lex_rank) | set(vec_rank)
        fused: dict[str, float] = {}
        for key in candidates:
            score = 0.0
            if key in lex_rank:
                score += self.alpha / (60 + lex_rank[key]) * 2
            if key in vec_rank:
                score += (1 - self.alpha) / (60 + vec_rank[key]) * 2
            fused[key] = score
        results = [
            SearchResult(
                self.chunks[key],
                fused[key],
                lexical_scores.get(key, 0.0),
                vector_scores.get(key, 0.0),
            )
            for key in candidates
            if key in self.chunks
        ]
        results.sort(key=lambda result: result.score, reverse=True)
        # Des fichiers dupliqués ou des chunks identiques ne doivent pas monopoliser le contexte.
        unique_results: list[SearchResult] = []
        seen_content: set[str] = set()
        for result in results:
            if result.chunk.content_hash in seen_content:
                continue
            seen_content.add(result.chunk.content_hash)
            unique_results.append(result)
            if len(unique_results) == top_k:
                break
        return unique_results

    def delete_document(self, document_id: str) -> None:
        removed = {key for key, chunk in self.chunks.items() if chunk.document_id == document_id}
        self.chunks = {key: chunk for key, chunk in self.chunks.items() if key not in removed}
        self.vector_store.delete_document(document_id)
        self._ordered = list(self.chunks.values())
        self.bm25 = (
            BM25Plus([tokenize(chunk.content) for chunk in self._ordered])
            if self._ordered
            else None
        )
