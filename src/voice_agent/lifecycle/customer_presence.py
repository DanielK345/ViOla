"""Tell the handoff queue when the customer hangs up."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from livekit.agents import AgentSession

from src.backend.services.handoff_service import HandoffService
from src.voice_agent.session_data import AloSMSessionData

logger = logging.getLogger("src.voice_agent.server")


def register_customer_presence(
    session: AgentSession[AloSMSessionData],
    *,
    service: HandoffService | None = None,
) -> Callable[[], Awaitable[None]]:
    """When the customer leaves the room, close their waiting handoff and free any operator seat.

    A customer who hangs up while waiting would otherwise stay in the queue until an operator accepted a
    call with nobody on the line. Once an operator holds the call the worker may already have shut down, so
    the operator console reports it too; both paths are idempotent, so doing both is safe.
    """

    handoffs = service or HandoffService()
    tasks: set[asyncio.Task[None]] = set()

    async def customer_left() -> None:
        try:
            await handoffs.mark_customer_left_durable(session_id=session.userdata.app_session_id)
        except Exception:
            logger.exception("could not record that the customer left session=%s", session.userdata.app_session_id)

    def on_disconnected(participant: object) -> None:
        if getattr(participant, "identity", None) != session.userdata.participant_identity:
            return
        task = asyncio.create_task(customer_left())
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    session.room_io.room.on("participant_disconnected", on_disconnected)

    async def drain() -> None:
        pending = tuple(tasks)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    return drain
