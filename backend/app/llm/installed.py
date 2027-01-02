"""Which Ollama models exist on this computer, and the best substitute for one that does not."""
from __future__ import annotations

import logging
import time

import httpx

from ..config import ollama_url, settings

logger = logging.getLogger("codemaster-ai")

CACHE_SECONDS = 15.0
_cache: tuple[float, list[str]] | None = None


class ModelNotInstalledError(RuntimeError):
    """The requested model is not in Ollama."""


def installed_models(refresh: bool = False) -> list[str] | None:
    """Return installed model names, or None when Ollama cannot be reached."""
    global _cache
    if not refresh and _cache and time.monotonic() - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    try:
        response = httpx.get(f"{ollama_url()}/api/tags", timeout=5.0)
        response.raise_for_status()
        names = [item["name"] for item in response.json().get("models", []) if item.get("name")]
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Could not list Ollama models: %s", exc)
        return None
    _cache = (time.monotonic(), names)
    return names


def find_installed(model: str, names: list[str]) -> str | None:
    """Match 'mistral' to 'mistral:7b-instruct', but never one size to another."""
    if model in names:
        return model
    if ":" in model:
        return None
    if f"{model}:latest" in names:
        return f"{model}:latest"
    return next((name for name in names if name.split(":", 1)[0] == model), None)


def resolve_model(model: str, explicit: bool = False) -> str:
    """Return a model that can really run.

    A model the user named is never swapped silently. An automatic choice falls
    back to the configured code model, then the fast one.
    """
    names = installed_models()
    if names is None:
        return model  # Ollama is down; the readiness check reports that
    found = find_installed(model, names)
    if found:
        return found
    if not explicit:
        for candidate in (settings.CODE_MODEL, settings.FAST_MODEL):
            found = find_installed(candidate, names)
            if found:
                return found
    usable = [name for name in names if "embed" not in name]
    raise ModelNotInstalledError(
        f"Model '{model}' is not installed. Installed: {', '.join(usable) or 'none'}. "
        f"To add it, run: ollama pull {model}"
    )
