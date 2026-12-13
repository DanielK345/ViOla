"""Operator console endpoints: live queue stream, a snapshot fallback, break toggle and availability."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from src.backend.api.routes.handoffs import _authenticated_user, _require_operator
from src.backend.hitl.hub import get_hub
from src.backend.hitl.stream import stream_events
from src.backend.schemas.handoff import BreakDTO
from src.backend.services.handoff_service import HandoffService

router = APIRouter(prefix="/hitl", tags=["hitl"])


@router.get("/stream")
async def stream(request: Request, authorization: str | None = Header(default=None)) -> StreamingResponse:
    operator = await _require_operator(authorization)
    events = stream_events(get_hub(), HandoffService(), str(operator["user_id"]), request.is_disconnected)
    return StreamingResponse(
        events,
        media_type="text/event-stream",
        # No caching and no proxy buffering, or the console would see updates in batches.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/queue")
async def queue(authorization: str | None = Header(default=None)) -> dict[str, object]:
    """The same snapshot the stream opens with, for a console that cannot hold a stream."""
    operator = await _require_operator(authorization)
    hub = get_hub()
    return {
        "entries": await HandoffService().list_queue_durable(),
        "availability": hub.availability(),
        "me": {"operator_id": str(operator["user_id"]), "on_break": hub.is_on_break(str(operator["user_id"]))},
    }


@router.post("/break")
async def set_break(body: BreakDTO, authorization: str | None = Header(default=None)) -> dict[str, object]:
    operator = await _require_operator(authorization)
    hub = get_hub()
    hub.set_break(str(operator["user_id"]), body.on_break)
    return {"on_break": hub.is_on_break(str(operator["user_id"])), "availability": hub.availability()}


@router.get("/availability")
async def availability(authorization: str | None = Header(default=None)) -> dict[str, int]:
    """Is anyone there to pick up? Any signed-in user may ask, so the assistant can be honest with a customer."""
    user = await _authenticated_user(authorization)
    if user is None:  # pragma: no cover - _authenticated_user raises
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Yêu cầu xác thực")
    return get_hub().availability()
