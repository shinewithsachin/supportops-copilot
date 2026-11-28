"""Embedding providers.

* `google_genai`: Gemini embeddings (free tier), reduced to `embedding_dim` dimensions.
* `hash`: deterministic feature-hashing embeddings. No API key, no network: used for tests,
  CI and offline demos. Retrieval quality is keyword-level, which hybrid search tolerates.

All vectors are L2-normalised so cosine similarity equals the dot product.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import re
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings

_TOKEN_RE = re.compile(r"[a-z0-9ऀ-ॿ]+")


def normalise(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        return vector
    return [v / norm for v in vector]


class Embedder(Protocol):
    model_name: str

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class HashEmbedder:
    """Signed feature hashing over unigrams and bigrams."""

    def __init__(self, dim: int) -> None:
        self.dim = dim
        self.model_name = f"hash-{dim}"

    def _bucket(self, feature: str) -> tuple[int, float]:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "little")
        return value % self.dim, 1.0 if (value >> 63) & 1 else -1.0

    def _embed(self, text: str) -> list[float]:
        tokens = _TOKEN_RE.findall(text.lower())
        vector = [0.0] * self.dim
        features = tokens + [f"{a}_{b}" for a, b in itertools.pairwise(tokens)]
        for feature in features:
            index, sign = self._bucket(feature)
            vector[index] += sign
        return normalise(vector)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class GoogleEmbedder:
    def __init__(self, model: str, dim: int) -> None:
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        self.dim = dim
        self.model_name = f"{model}-{dim}"
        self._client = GoogleGenerativeAIEmbeddings(model=model, output_dimensionality=dim)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = await self._client.aembed_documents(
            texts, task_type="RETRIEVAL_DOCUMENT", output_dimensionality=self.dim
        )
        return [normalise(list(v)) for v in vectors]

    async def embed_query(self, text: str) -> list[float]:
        vector = await self._client.aembed_query(
            text, task_type="RETRIEVAL_QUERY", output_dimensionality=self.dim
        )
        return normalise(list(vector))


@lru_cache
def get_embedder() -> Embedder:
    settings = get_settings()
    if settings.embeddings_provider == "google_genai":
        return GoogleEmbedder(settings.embeddings_model, settings.embedding_dim)
    return HashEmbedder(settings.embedding_dim)
