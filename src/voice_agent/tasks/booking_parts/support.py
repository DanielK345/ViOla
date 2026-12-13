"""Draft access, state commit and durability guards for BookingTask."""

from __future__ import annotations

import logging
import time

from livekit.agents import RunContext, ToolError, llm

from src.core.domain.quote import QuoteSnapshot
from src.voice_agent.persistence import (
    VoiceStateConflictError,
)
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.state_sync import publish_booking_state

logger = logging.getLogger("src.voice_agent.tasks.booking")


class BookingTaskSupportMixin:
    """Draft access, state commit and durability guards for BookingTask."""

    @staticmethod
    def _draft(context: RunContext[AloSMSessionData]):
        return context.userdata.booking_draft

    def _latest_user_message(self) -> llm.ChatMessage | None:
        for item in reversed(self.chat_ctx.items):
            if getattr(item, "role", None) == "user":
                return item if isinstance(item, llm.ChatMessage) else None
        return None

    async def _interrupt_stale_speech(self, context: RunContext[AloSMSessionData]) -> None:
        """Cancel pre-tool speech so stale quote/location text is never played."""

        try:
            await context.session.interrupt()
        except RuntimeError:
            # A tool can run after speech has already completed or during startup.
            return

    async def _refresh_quote_after_change(self, context: RunContext[AloSMSessionData]) -> QuoteSnapshot | None:
        """Re-issue a quote after a correction when all booking fields remain present."""

        draft = self._draft(context)
        if draft.pickup is None or draft.destination is None or draft.vehicle_type is None:
            return None
        if self._persistence_unavailable(context.userdata):
            # Callers treat None as "quote not refreshed"; estimate_fare then
            # reports the unavailable state explicitly instead of writing.
            await self._commit(context)
            return None
        async with context.with_filler(
            "Đang tính lại báo giá, bạn chờ một chút nhé.",
            delay=0.8,
        ):
            try:
                quote = await self._quotes.estimate(
                    user_id=context.userdata.user_id,
                    app_session_id=context.userdata.app_session_id,
                    draft=draft,
                )
                draft.set_quote(quote)
                draft.request_confirmation()
            except ValueError:
                context.userdata.record_failure(
                    "QUOTE_UNAVAILABLE",
                    "Chưa thể tính lại báo giá từ thông tin mới.",
                    fallback_action="retry",
                )
                await self._commit(context)
                return None
            context.userdata.clear_failure()
            await self._commit(context)
            return quote

    def _persistence_unavailable(self, userdata: AloSMSessionData) -> bool:
        """Return True and record a handoff failure when session state is not durable.

        Quote and booking rows are written through their own repositories, while
        ``DatabaseVoiceStateStore.save`` is a no-op once persistence is disabled
        (restore timeout, ended session, or existing booking). Writing them anyway
        leaves rows that no session state references, so those writes fail closed.
        """

        if userdata.persistence_enabled:
            return False
        userdata.record_failure(
            "SESSION_RECOVERY_FAILED",
            "Phiên đặt xe chưa được lưu bền vững nên không thể tạo báo giá hoặc đặt chuyến.",
            retryable=False,
            fallback_action="handoff",
        )
        return True

    def _require_durable_state(self, context: RunContext[AloSMSessionData]) -> None:
        if self._persistence_unavailable(context.userdata):
            raise ToolError("SESSION_PERSISTENCE_UNAVAILABLE")

    async def _commit(self, context: RunContext[AloSMSessionData]) -> None:
        commit_started = time.perf_counter()
        state_started = time.perf_counter()
        try:
            await self._state_store.save(context.userdata)
        except VoiceStateConflictError as exc:
            logger.info(
                "[PERF-VOICE] stage=task.commit.state_store call_id=%s duration_ms=%.3f result=conflict",
                context.userdata.call_id,
                (time.perf_counter() - state_started) * 1000,
            )
            context.userdata.record_failure(
                "STATE_CONFLICT",
                "Phiên này vừa được cập nhật ở kết nối khác.",
                retryable=False,
                fallback_action="handoff",
            )
            await publish_booking_state(context.session)
            raise ToolError("STATE_CONFLICT") from exc
        logger.info(
            "[PERF-VOICE] stage=task.commit.state_store call_id=%s duration_ms=%.3f result=ok",
            context.userdata.call_id,
            (time.perf_counter() - state_started) * 1000,
        )
        await publish_booking_state(context.session)
        logger.info(
            "[PERF-VOICE] stage=task.commit.total call_id=%s duration_ms=%.3f result=ok",
            context.userdata.call_id,
            (time.perf_counter() - commit_started) * 1000,
        )
