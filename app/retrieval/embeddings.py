"""Embedders déterministes de test et Sentence Transformers optionnel."""

import hashlib
import re
from collections import Counter
from collections.abc import Sequence


class HashEmbedder:
    """Embedding lexical déterministe, utile hors ligne et pour les tests."""

    def __init__(self, dimensions: int = 384) -> None:
        self.dimensions = dimensions

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        words = re.findall(r"[\w.-]+", text.lower())
        for token, count in Counter(words).items():
            index = (
                int.from_bytes(hashlib.sha256(token.encode()).digest()[:4], "big") % self.dimensions
            )
            vector[index] += float(count)
        norm = sum(value * value for value in vector) ** 0.5
        return [value / norm for value in vector] if norm else vector

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self.model.encode(list(texts), normalize_embeddings=True).tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.model.encode([text], normalize_embeddings=True)[0].tolist()
