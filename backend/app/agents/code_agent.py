from __future__ import annotations

from typing import Any

from ..services.router_service import classify_query_intent


def _retrieve_context(vector_service: Any, prompt: str) -> Any:
    if hasattr(vector_service, "retrieve"):
        return vector_service.retrieve(prompt)
    if hasattr(vector_service, "search"):
        return vector_service.search(prompt)
    if hasattr(vector_service, "query"):
        return vector_service.query(prompt)
    raise RuntimeError("Vector service does not expose a retrieval method")


def process_code_request(prompt: str, vector_service=None):
    """Route a coding request to repository retrieval only when local context is needed."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")

    intent = classify_query_intent(prompt)
    is_greenfield = any(
        keyword in prompt.lower()
        for keyword in ("write a", "create a", "build a", "generate a", "code a")
    )
    if is_greenfield or intent != "LOCAL_RAG" or vector_service is None:
        return None

    try:
        return _retrieve_context(vector_service, prompt)
    except Exception as exc:
        raise RuntimeError("Repository context retrieval failed") from exc
