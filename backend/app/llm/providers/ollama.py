from __future__ import annotations

import logging
import os
from typing import Any, Dict

import httpx

from ...config import ollama_url, settings
from .base import BaseLLMProvider

logger = logging.getLogger("codemaster-ai")


class OllamaProvider(BaseLLMProvider):
    """Runs an already-selected model on the local Ollama server."""

    def __init__(self, provider_name: str | None = None):
        super().__init__(provider_name or "ollama")
        self.base_url = ollama_url()
        self._last_error: str | None = None

    @staticmethod
    def _enabled() -> bool:
        value = os.getenv("OLLAMA_ENABLED")
        if value is not None:
            return value.lower() not in ("false", "0", "no", "off")
        return bool(settings.OLLAMA_ENABLED)

    async def generate(self, prompt: str, model: str | None = None) -> str:
        payload = {
            "model": model or settings.CODE_MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": settings.GENERATION_TEMPERATURE,
                "top_p": settings.GENERATION_TOP_P,
                "top_k": settings.GENERATION_TOP_K,
                "num_ctx": settings.NUM_CTX,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
                response = await client.post(f"{self.base_url}/api/generate", json=payload)
            if response.status_code != 200:
                raise RuntimeError(response.text.strip() or f"HTTP {response.status_code}")
            result = response.json().get("response")
            if not isinstance(result, str):
                raise RuntimeError("malformed response")
        except (httpx.HTTPError, ValueError, RuntimeError) as exc:
            self._last_error = str(exc) or type(exc).__name__
            logger.error("Ollama generation failed: %s", self._last_error)
            raise RuntimeError(f"Ollama: {self._last_error}") from exc
        self._last_error = None
        return result

    def is_ready(self) -> bool:
        if not self._enabled():
            self._last_error = "Ollama provider is disabled"
            return False
        try:
            response = httpx.get(f"{self.base_url}/api/tags", timeout=5.0)
            return self._record(response)
        except httpx.HTTPError as exc:
            return self._record_error(exc)

    async def check_connection(self) -> bool:
        if not self._enabled():
            self._last_error = "Ollama provider is disabled"
            return False
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/api/tags")
            return self._record(response)
        except httpx.HTTPError as exc:
            return self._record_error(exc)

    def _record(self, response: httpx.Response) -> bool:
        ok = response.status_code == 200
        self._last_error = None if ok else f"Ollama health check returned {response.status_code}"
        return ok

    def _record_error(self, exc: Exception) -> bool:
        self._last_error = str(exc) or type(exc).__name__
        logger.warning("Ollama is not reachable: %s", self._last_error)
        return False

    def get_status(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_name,
            "ready": self._last_error is None and self._enabled(),
            "base_url": self.base_url,
            "last_error": self._last_error,
        }
