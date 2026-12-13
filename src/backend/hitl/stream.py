"""Server-sent events for operator consoles: a full snapshot first, then deltas.

A console that falls behind is not patched up with partial data. Its next delivery is a complete snapshot,
so a lagging console costs bandwidth and never a waiting customer.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi.encoders import jsonable_encoder

from src.backend.hitl.hub import HitlHub, PresenceChanged, QueueChanged
from src.backend.services.handoff_service import HandoffService

HEARTBEAT_SECONDS = 15.0


def encode_event(name: str, data: object) -> str:
    return f"event: {name}\ndata: {json.dumps(jsonable_encoder(data), ensure_ascii=False)}\n\n"


async def _snapshot(hub: HitlHub, service: HandoffService, operator_id: str) -> str:
    return encode_event(
        "snapshot",
        {
            "entries": await service.list_queue_durable(),
            "availability": hub.availability(),
            "me": {"operator_id": operator_id, "on_break": hub.is_on_break(operator_id)},
        },
    )


async def stream_events(
    hub: HitlHub,
    service: HandoffService,
    operator_id: str,
    is_disconnected: Callable[[], Awaitable[bool]],
    *,
    heartbeat: float = HEARTBEAT_SECONDS,
) -> AsyncIterator[str]:
    subscription = hub.subscribe(operator_id)
    try:
        # Subscribe before reading the snapshot: an update that lands in between is then delivered after it
        # instead of lost, and replaying it is harmless because entries carry their own state.
        yield await _snapshot(hub, service, operator_id)
        while not await is_disconnected():
            try:
                event = await asyncio.wait_for(subscription.events.get(), timeout=heartbeat)
            except TimeoutError:
                if subscription.take_stale():
                    subscription.supersede()
                    yield await _snapshot(hub, service, operator_id)
                else:
                    yield ": ping\n\n"
                continue
            if subscription.take_stale():
                subscription.supersede()
                yield await _snapshot(hub, service, operator_id)
            elif isinstance(event, QueueChanged):
                yield encode_event("queue.updated", {"entry": event.entry})
            elif isinstance(event, PresenceChanged):
                yield encode_event(
                    "presence",
                    {"availability": hub.availability(), "me": {"on_break": hub.is_on_break(operator_id)}},
                )
    finally:
        hub.unsubscribe(subscription)
