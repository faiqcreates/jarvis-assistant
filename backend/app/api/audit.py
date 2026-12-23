"""Audit log and usage endpoints (read-only)."""

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from app.security import SessionDep

router = APIRouter(prefix="/api")


@router.get("/audit")
async def audit_events(
    request: Request,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, Any]:
    return {"events": request.app.state.audit.recent(limit)}


@router.get("/usage")
async def usage(request: Request, session: SessionDep) -> dict[str, Any]:
    return {
        "day_basis": "UTC",
        "today": request.app.state.audit.usage_today(),
        "rate_limit": request.app.state.last_rate_limit,
    }
