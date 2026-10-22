"""Adaptateur Qdrant, compatible avec son mode local en mémoire."""

from qdrant_client import QdrantClient, models

from app.schemas.rag import Chunk


class QdrantVectorStore:
    def __init__(self, collection: str, dimensions: int, *, url: str = "") -> None:
        self.client = QdrantClient(url=url) if url else QdrantClient(":memory:")
        self.collection = collection
        self.dimensions = dimensions
        if not self.client.collection_exists(collection):
            self.client.create_collection(
                collection_name=collection,
                vectors_config=models.VectorParams(
                    size=dimensions, distance=models.Distance.COSINE
                ),
            )

    def upsert(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        points = [
            models.PointStruct(id=chunk.chunk_id, vector=vector, payload=_payload(chunk))
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        if points:
            self.client.upsert(collection_name=self.collection, points=points, wait=True)

    def search(self, vector: list[float], limit: int) -> list[tuple[str, float]]:
        hits = self.client.query_points(
            collection_name=self.collection, query=vector, limit=limit
        ).points
        return [(str(hit.id), float(hit.score)) for hit in hits]

    def delete_document(self, document_id: str) -> None:
        self.client.delete(
            collection_name=self.collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id", match=models.MatchValue(value=document_id)
                        )
                    ]
                )
            ),
        )


def _payload(chunk: Chunk) -> dict:
    return {
        "document_id": chunk.document_id,
        "source": chunk.source,
        "content": chunk.content,
        "content_hash": chunk.content_hash,
        "page_number": chunk.page_number,
        "section_title": chunk.section_title,
        "created_at": chunk.created_at.isoformat(),
        "metadata": chunk.metadata,
    }
