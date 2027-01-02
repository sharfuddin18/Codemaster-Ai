import asyncio
import os

from fastapi import APIRouter, HTTPException, Request

from ..config import settings
from ..llm.factory import LLMFactory
from ..llm.installed import find_installed, installed_models
from database.db import get_state

router = APIRouter(tags=["Health"])


@router.get("/")
async def root(request: Request):
    return {
        "status": "online",
        "service": request.app.title,
        "version": request.app.version,
        "docs_url": "/docs",
        "health_check_url": "/health",
        "agent_activated": request.app.state.activated,
    }


async def health_check() -> dict:
    """Say whether Codemaster can answer. Nothing is generated."""
    provider = LLMFactory.create_provider(os.getenv("LLM_PROVIDER") or settings.LLM_PROVIDER)
    ready = await provider.check_connection()
    details = provider.get_status()
    details["ready"] = ready
    return {
        "status": "healthy" if ready else "degraded",
        "provider": provider.provider_name,
        "details": details,
    }


@router.get("/health")
async def health():
    result = await health_check()
    state = get_state()
    result["activated"] = state["activated"]
    result["active_agent"] = state["agent"] or "auto"
    if result["provider"] == "ollama" and result["details"]["ready"]:
        names = await asyncio.to_thread(installed_models, True) or []
        needed = [settings.CODE_MODEL] + ([settings.EMBED_MODEL] if settings.EMBEDDINGS != "hash" else [])
        missing = [name for name in needed if not find_installed(name, names)]
        result["missing_models"] = missing
        if missing:
            result["status"] = "degraded"
    return result


@router.get("/models")
def models():
    """List the models installed in Ollama."""
    names = installed_models(refresh=True)
    if names is None:
        raise HTTPException(status_code=503, detail="Ollama is not running")
    return {"models": names}
