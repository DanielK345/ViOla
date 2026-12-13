"""Silence the AI when an operator joins the room."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable

from livekit.agents import (
    AgentSession,
)

from src.backend.services.handoff_service import HandoffService
from src.voice_agent.persistence import VoiceStateStore
from src.voice_agent.session_data import AloSMSessionData, HandoffState
from src.voice_agent.state_sync import publish_booking_state

logger = logging.getLogger("src.voice_agent.server")


def register_operator_takeover(
    session: AgentSession[AloSMSessionData],
    state_store: VoiceStateStore,
) -> Callable[[], Awaitable[None]]:
    """Stop the AI when an authenticated operator joins the active Room.

    The operator is a normal LiveKit participant with trusted metadata. The
    backend still owns role/acceptance checks; this hook only reacts to the
    participant that was allowed into the Room and hands media control over.
    """

    takeover_lock = asyncio.Lock()
    takeover_tasks: set[asyncio.Task[None]] = set()
    takeover_started = False

    async def takeover(participant: object) -> None:
        nonlocal takeover_started
        metadata_raw = str(getattr(participant, "metadata", "") or "")
        try:
            metadata = json.loads(metadata_raw)
        except (TypeError, json.JSONDecodeError):
            return
        if metadata.get("role") != "operator":
            return
        handoff_id = str(metadata.get("handoff_id") or "")
        operator_id = str(metadata.get("operator_id") or "")
        current = session.userdata.handoff
        if not handoff_id or not operator_id or current is None or current.handoff_id != handoff_id:
            return
        async with takeover_lock:
            if takeover_started:
                return
            takeover_started = True
            try:
                await HandoffService().connect_handoff_durable(handoff_id, operator_id)
            except Exception:
                logger.exception("failed to mark operator handoff connected id=%s", handoff_id)
            session.userdata.handoff = HandoffState(
                handoff_id=handoff_id,
                status="connected",
                reason_code=current.reason_code,
                operator_id=operator_id,
                room_name=current.room_name or session.room_io.room.name,
            )
            await state_store.save(session.userdata)
            await publish_booking_state(session)
            await session.userdata.republish_core_state()
            session.interrupt()
            session.input.set_audio_enabled(False)
            session.output.set_audio_enabled(False)
            # LiveKit keeps the customer and operator in the Room after the
            # agent session shuts down; this prevents the AI from hearing or
            # speaking over the human takeover.
            session.shutdown(drain=False)

    def on_participant_connected(participant: object) -> None:
        task = asyncio.create_task(takeover(participant))
        takeover_tasks.add(task)
        task.add_done_callback(takeover_tasks.discard)

    session.room_io.room.on("participant_connected", on_participant_connected)
    for participant in session.room_io.room.remote_participants.values():
        on_participant_connected(participant)

    async def drain() -> None:
        current_task = asyncio.current_task()
        pending = tuple(task for task in takeover_tasks if task is not current_task)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    return drain
