"""Restore a draft before the AgentSession starts, with a safe fallback."""

from __future__ import annotations

import asyncio
import logging

from src.voice_agent.persistence import VoiceStateStore
from src.voice_agent.session_data import AloSMSessionData

logger = logging.getLogger("src.voice_agent.server")


async def restore_session_data(
    userdata: AloSMSessionData,
    state_store: VoiceStateStore,
    *,
    timeout_seconds: float | None = None,
) -> bool:
    """Restore a draft before AgentSession starts, with an explicit safe fallback."""

    try:
        async with asyncio.timeout(timeout_seconds):
            recovered = await state_store.restore(userdata)
        return recovered
    except Exception:
        logger.exception("failed to restore LiveKit voice state")
        # A timed-out store is not safe for later writes in the same call. Keep
        # the conversation available in memory and avoid blocking every tool turn.
        userdata.persistence_enabled = False
        userdata.record_failure(
            "SESSION_RECOVERY_FAILED",
            "Không thể khôi phục phiên trước; cuộc gọi tiếp tục với trạng thái mới.",
            fallback_action="none",
        )
        return False
