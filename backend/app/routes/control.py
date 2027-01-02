import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import settings
from ..llm.installed import ModelNotInstalledError, installed_models, resolve_model
from database.db import set_state

logger = logging.getLogger("codemaster-ai")
router = APIRouter(tags=["Control"])


class AgentChoice(BaseModel):
    agent_name: str = Field(..., min_length=1, max_length=200)


@router.post("/activate")
async def activate_ai(request: Request):
    """Activate the AI agent to enable code generation and fixing."""
    set_state(True)
    request.app.state.activated = True
    logger.info("AI agent activated")
    return {"status": "activated", "message": "AI agent is active."}


@router.post("/activate-agent")
def activate_agent(request: Request, payload: AgentChoice):
    """Switch on and use one chosen model. 'auto' goes back to automatic choice."""
    name = payload.agent_name.strip()
    if name.lower() == "auto":
        chosen = ""
    else:
        if installed_models(refresh=True) is None:
            raise HTTPException(status_code=503, detail="Ollama is not running")
        # The plain family name means the main code model when that is installed
        wanted = settings.CODE_MODEL if name.lower() == settings.CODE_MODEL.split(":")[0] else name
        try:
            chosen = resolve_model(wanted, explicit=True)
        except ModelNotInstalledError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    set_state(True, agent=chosen)
    request.app.state.activated = True
    return {"status": "activated", "agent": chosen or "auto"}


@router.post("/deactivate")
async def deactivate_ai(request: Request):
    """Deactivate the AI agent to disable code generation and fixing."""
    set_state(False)
    request.app.state.activated = False
    logger.info("AI agent deactivated")
    return {"status": "deactivated", "message": "AI agent is inactive."}
