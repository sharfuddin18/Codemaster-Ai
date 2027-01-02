"""Scores documents against a question using their vectors."""
from typing import Any, Dict, List, Optional

import numpy as np

from ..utils.embeddings import embed


class VectorService:
    def __init__(self, engine=None):
        self.engine = engine
        self.ids: List[str] = []
        self.embeddings: Optional[np.ndarray] = None

    def index_documents(self, documents: List[Dict[str, Any]]) -> None:
        """Accept {'id', 'content'} documents, reusing the engine's vectors when they match."""
        documents = [doc for doc in (documents or []) if isinstance(doc, dict)]
        self.ids = [str(doc.get("id")) for doc in documents]
        texts = [str(doc.get("content", "")) for doc in documents]
        index = getattr(self.engine, "index", None)
        if not texts:
            self.embeddings = None
        elif index is not None and texts == self.engine.chunks and index.ntotal == len(texts):
            self.embeddings = np.asarray(index.reconstruct_n(0, index.ntotal), dtype="float32")
        else:
            self.embeddings = embed(texts)

    def query(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Return the closest documents. 'similarity' is the cosine; 'score' maps it to 0-1."""
        if not isinstance(query, str) or not query.strip() or not isinstance(top_k, int) or top_k < 1:
            return []
        if self.embeddings is None:
            return []
        similarity = self.embeddings @ embed([query], query=True)[0]
        results = [
            {"id": doc_id, "similarity": float(value), "score": float(np.clip((value + 1.0) / 2.0, 0.0, 1.0))}
            for doc_id, value in zip(self.ids, similarity)
        ]
        results.sort(key=lambda item: (-item["similarity"], item["id"]))
        return results[:top_k]

    retrieve = query
