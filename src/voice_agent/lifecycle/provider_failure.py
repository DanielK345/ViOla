"""Persist STT/TTS/LLM provider failures into the session state."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from livekit.agents import (
    AgentSession,
    llm,
    stt,
    tts,
)
from livekit.agents.voice.events import ErrorEvent

from src.voice_agent.persistence import VoiceStateStore
from src.voice_agent.session_data import AloSMSessionData, FailureCode, FallbackAction
from src.voice_agent.state_sync import publish_booking_state

logger = logging.getLogger("src.voice_agent.server")


def _provider_failure(event: ErrorEvent) -> tuple[FailureCode, str, FallbackAction]:
    kind = f"{type(event.source).__name__} {type(event.error).__name__}".lower()
    if "stt" in kind:
        return "STT_UNAVAILABLE", "Nhận dạng giọng nói tạm thời lỗi.", "repeat_or_text"
    if "tts" in kind:
        return "TTS_UNAVAILABLE", "Phát giọng nói tạm thời lỗi; bạn có thể đọc tin nhắn.", "retry"
    return "LLM_UNAVAILABLE", "Tổng đài xử lý tạm thời lỗi.", "retry"


def register_provider_failure_sync(
    session: AgentSession[AloSMSessionData],
    state_store: VoiceStateStore,
) -> Callable[[], Awaitable[None]]:
    """Map native LiveKit provider errors to the public recovery contract."""

    failure_lock = asyncio.Lock()
    failure_tasks: set[asyncio.Task[None]] = set()

    async def persist_failure(event: ErrorEvent) -> None:
        # LiveKit already retries errors marked recoverable. Publishing those as
        # customer-facing failures makes a healthy retry look like an outage.
        if bool(getattr(event.error, "recoverable", False)):
            logger.info("LiveKit provider retry in progress source=%s", type(event.source).__name__)
            return

        # Follow LiveKit's documented continuation strategy. LLM/TTS instances
        # are recreated on the next turn; STT owns a long-lived stream and needs
        # the current Agent re-applied to restart it. Text input remains available
        # through RoomIO while the customer sees the typed fallback state.
        if isinstance(event.source, stt.STT):
            current_agent = session.current_agent
            if current_agent is not None:
                session.update_agent(current_agent)
            event.error.recoverable = True
        elif isinstance(event.source, (llm.LLM, tts.TTS)):
            event.error.recoverable = True

        async with failure_lock:
            code, message, fallback = _provider_failure(event)
            session.userdata.record_failure(code, message, fallback_action=fallback)
            try:
                await state_store.save(session.userdata)
            except Exception:
                logger.exception("failed to persist LiveKit provider failure")
            await publish_booking_state(session)
            await session.userdata.republish_core_state()

    @session.on("error")
    def on_error(event: ErrorEvent) -> None:
        task = asyncio.create_task(persist_failure(event))
        failure_tasks.add(task)
        task.add_done_callback(failure_tasks.discard)

    async def drain_failure_tasks() -> None:
        if failure_tasks:
            await asyncio.gather(*tuple(failure_tasks), return_exceptions=True)

    return drain_failure_tasks
