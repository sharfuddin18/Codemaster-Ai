"""Turns text into vectors, using the local Ollama embedding model."""
from __future__ import annotations

import hashlib
import re

import httpx
import numpy as np

from ..config import ollama_url, settings

BATCH = 16
HASH_DIMENSION = 256


class EmbeddingError(RuntimeError):
    """The embedding model could not be used."""


def embedding_name() -> str:
    """Identify the vectors, so an index is never mixed between models."""
    return "hash" if settings.EMBEDDINGS == "hash" else settings.EMBED_MODEL


def _hash_vectors(texts: list[str]) -> np.ndarray:
    vectors = np.zeros((len(texts), HASH_DIMENSION), dtype="float32")
    for row, text in enumerate(texts):
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.md5(token.encode(), usedforsecurity=False).digest()
            vectors[row, int.from_bytes(digest[:2], "big") % HASH_DIMENSION] += 1.0
    return vectors


def embed(texts: list[str], query: bool = False) -> np.ndarray:
    """Return one unit-length vector per text. Raises rather than guessing."""
    if not texts:
        return np.empty((0, 0), dtype="float32")
    if settings.EMBEDDINGS == "hash":
        vectors = _hash_vectors(texts)
    else:
        # nomic-embed-text is trained with these two prefixes
        prefix = ""
        if settings.EMBED_MODEL.startswith("nomic-embed-text"):
            prefix = "search_query: " if query else "search_document: "
        rows: list[list[float]] = []
        try:
            with httpx.Client(timeout=settings.OLLAMA_TIMEOUT) as client:
                for start in range(0, len(texts), BATCH):
                    batch = [prefix + text for text in texts[start:start + BATCH]]
                    response = client.post(
                        f"{ollama_url()}/api/embed",
                        json={"model": settings.EMBED_MODEL, "input": batch, "truncate": True},
                    )
                    if response.status_code != 200:
                        raise EmbeddingError(
                            f"Search model '{settings.EMBED_MODEL}' failed: {response.text.strip()}. "
                            f"If it is missing, run: ollama pull {settings.EMBED_MODEL}"
                        )
                    rows.extend(response.json()["embeddings"])
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise EmbeddingError(f"Could not reach the search model in Ollama: {exc}") from exc
        if len(rows) != len(texts):
            raise EmbeddingError("The search model returned the wrong number of vectors")
        vectors = np.asarray(rows, dtype="float32")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.where(norms == 0, 1.0, norms)
