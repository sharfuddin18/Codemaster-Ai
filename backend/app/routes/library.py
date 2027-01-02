"""Manage what Codemaster has learned and what it remembers."""
import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services.knowledge import knowledge
from ..services.memory import memory
from ..utils.embeddings import EmbeddingError

logger = logging.getLogger("codemaster-ai")
router = APIRouter()


class FolderRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000, description="Full path of a folder or file")


class FactRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)


def _run(action, *args) -> dict:
    """Turn expected problems into clear answers."""
    try:
        return action(*args)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (EmbeddingError, RuntimeError, OSError) as exc:
        logger.exception("Library action failed")
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# These are plain functions, so FastAPI runs the slow indexing outside the main loop.


@router.get("/knowledge", tags=["Your files"])
def list_knowledge():
    return _run(knowledge.status)


@router.post("/knowledge", tags=["Your files"])
def learn(payload: FolderRequest):
    """Learn a folder. Running it again only reads files that changed."""
    return _run(knowledge.add, payload.path)


@router.post("/knowledge/refresh", tags=["Your files"])
def refresh():
    return _run(knowledge.refresh)


@router.post("/knowledge/remove", tags=["Your files"])
def remove(payload: FolderRequest):
    """Forget a folder. Your files are not touched."""
    return _run(knowledge.remove, payload.path)


@router.get("/memory", tags=["Memory"])
def show_memory(session: str = "default", limit: int = 20):
    return {"session": session, "facts": memory.facts(), "turns": memory.turns(session, max(1, min(limit, 200)))}


@router.post("/memory/facts", tags=["Memory"])
def remember(payload: FactRequest):
    if not payload.text.strip():
        raise HTTPException(status_code=422, detail="Nothing to remember")
    memory.remember(payload.text)
    return {"facts": memory.facts()}


@router.delete("/memory/facts/{fact_id}", tags=["Memory"])
def forget_fact(fact_id: int):
    if not memory.forget(fact_id):
        raise HTTPException(status_code=404, detail=f"No fact number {fact_id}")
    return {"facts": memory.facts()}


@router.delete("/memory", tags=["Memory"])
def clear_conversation(session: str = "default"):
    """Clear one conversation. Remembered facts are kept."""
    return {"session": session, "removed": memory.clear(session)}
