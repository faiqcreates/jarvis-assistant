"""Tool activity for this session (read-only)."""

from typing import Any

from fastapi import APIRouter, Request

from app.security import SessionDep
from app.tools.apps import titles

router = APIRouter(prefix="/api")


@router.get("/activity")
async def activity(request: Request, session: SessionDep) -> dict[str, Any]:
    folder = request.app.state.folder
    enabled = request.app.state.router.provider.is_local
    return {
        "enabled": enabled,
        "folder": folder.display if enabled else None,
        "apps": titles() if enabled else None,
        "problem": folder.problem() if enabled else None,
        "items": session.activity.recent(),
    }
