"""Handle text typed into a live call."""

from __future__ import annotations

from livekit.agents import (
    AgentSession,
)
from livekit.agents.voice.room_io import TextInputEvent


async def _handle_text_input(session: AgentSession, event: TextInputEvent) -> None:
    """Route chat text through a forced LiveKit interruption.

    The default RoomIO callback uses a non-forced interruption and can reject
    text sent while the current speech explicitly disallows interruptions.
    """
    async with session._claim_user_turn():
        await session.interrupt(force=True)
        session.generate_reply(user_input=event.text)
