"""Operator handoff behavior of AloSMAgent."""

import json
import logging
from typing import Any

from livekit.agents import StopResponse, function_tool

from src.voice_agent.session_data import (
    HandoffState,
)
from src.voice_agent.state_sync import publish_booking_state

logger = logging.getLogger(__name__)

logger = logging.getLogger("src.voice_agent.agent")



class HandoffToolsMixin:
    """Handoff wait state, handoff creation and the request_handoff tool."""

    def _handoff_extra_context(self) -> dict[str, object] | None:
        """The booking core's latest snapshot and transcript, when it is the one driving the call."""

        provider = getattr(self, "handoff_context", None)
        if provider is None:
            return None
        try:
            return provider()
        except Exception:
            # A handoff without extra context is far better than no handoff.
            logger.exception("could not collect handoff context")
            return None

    @staticmethod
    def _handoff_is_active(response: str) -> bool:
        try:
            status = str(json.loads(response).get("status") or "")
        except json.JSONDecodeError:
            return False
        return status in {"pending", "accepted", "connected"}

    def _enter_handoff_wait(
        self,
        *,
        acknowledgement_text: str | None = None,
        acknowledgement_handle: Any | None = None,
    ) -> None:
        """Keep the Room alive for the operator while making the AI quiescent."""

        if self._handoff_wait_started:
            return
        self._handoff_wait_started = True
        self.session.input.set_audio_enabled(False)
        acknowledgement = acknowledgement_handle or self.session.say(
            acknowledgement_text or "Tôi đã chuyển yêu cầu của bạn đến tổng đài viên. Vui lòng chờ trong giây lát.",
            allow_interruptions=False,
        )
        acknowledgement.add_done_callback(lambda _: self.session.output.set_audio_enabled(False))

    async def _cancel_handoff(self) -> bool:
        """Take the customer back out of the operator queue so the assistant can carry on.

        False when it is too late: an operator accepted (or the AI is already muted for a legacy wait). The
        queue decides, not this process, so a second tap and an operator's accept cannot both win.
        """
        data = self._session_data
        if data is None or self._handoff_wait_started:
            return False
        current = data.handoff
        if current is None or current.status != "pending":
            return False
        if not await self._handoffs.cancel_waiting(data.app_session_id):
            return False
        data.handoff = None
        data.handoff_requested = False
        data.clear_failure()
        await self._state_store.save(data)
        await publish_booking_state(self.session)
        logger.info("handoff_cancelled_by_customer session=%s", data.app_session_id)
        return True

    async def _create_handoff(self, reason: str) -> str:
        if self._session_data is None:
            return json.dumps(
                {"status": "failed", "message": "Chưa có phiên để chuyển tổng đài viên."},
                ensure_ascii=False,
            )
        current = self._session_data.handoff
        if current is not None and current.status in {"pending", "accepted", "connected"}:
            return json.dumps(
                {"status": current.status, "handoff_id": current.handoff_id},
                ensure_ascii=False,
            )
        room = getattr(getattr(self.session, "room_io", None), "room", None)
        room_name = getattr(room, "name", None)
        logger.info("handoff_create_started session=%s", self._session_data.app_session_id)
        try:
            record = await self._handoffs.create(
                self._session_data,
                reason=reason,
                room_name=room_name,
                extra_context=self._handoff_extra_context(),
            )
            self._session_data.handoff_requested = True
            self._session_data.handoff = HandoffState(
                handoff_id=str(record["handoff_id"]),
                status="pending",
                reason_code=str(record.get("reason_code") or "USER_REQUEST"),
                room_name=str(record.get("room_name") or room_name or "") or None,
            )
            self._session_data.record_failure(
                "HANDOFF_REQUIRED",
                "Yêu cầu đã được chuyển tới tổng đài viên.",
                retryable=False,
                fallback_action="handoff",
            )
            await self._state_store.save(self._session_data)
            await publish_booking_state(self.session)
            logger.info(
                "handoff_created session=%s handoff_id=%s status=pending",
                self._session_data.app_session_id,
                record["handoff_id"],
            )
            return json.dumps(
                {
                    "status": "pending",
                    "handoff_id": record["handoff_id"],
                    "instruction": "Đã tạo yêu cầu. Hãy báo khách chờ tổng đài viên nhận cuộc gọi.",
                },
                ensure_ascii=False,
            )
        except Exception:
            logger.exception("failed to create top-level human handoff session=%s", self._session_data.app_session_id)
            self._session_data.record_failure(
                "HANDOFF_REQUIRED",
                "Chưa thể tạo yêu cầu chuyển tổng đài viên.",
                retryable=True,
                fallback_action="retry",
            )
            await publish_booking_state(self.session)
            return json.dumps(
                {"status": "failed", "message": "Chưa thể tạo yêu cầu chuyển tổng đài viên."},
                ensure_ascii=False,
            )

    @function_tool()
    async def request_handoff(self, reason: str) -> str:
        """Tạo yêu cầu chuyển cuộc gọi tới tổng đài viên thật.

        Chỉ gọi khi khách yêu cầu rõ ràng gặp người thật, tổng đài viên, nhân
        viên hỗ trợ, operator hoặc yêu cầu chuyển máy. Đây là capability của
        AloSMAgent; BookingTask chỉ trả về needs_handoff để Supervisor xử lý.

        Không gọi cho câu hỏi mà tool khác có thể xử lý và không dùng để thay
        thế việc hỏi lại booking còn thiếu nếu khách chưa yêu cầu người thật.

        Args:
            reason: Lý do ngắn gọn, trung thực, có thể dùng nguyên văn yêu cầu
                của khách; không thêm suy đoán nhạy cảm.

        Returns:
            JSON chứa status và handoff_id khi tạo thành công, hoặc status
            failed nếu chưa thể tạo. Với status pending, hệ thống sẽ báo khách
            chờ tổng đài viên và AI không tiếp tục hội thoại đặt xe.
        """
        result = await self._create_handoff(reason)
        if self._handoff_is_active(result):
            self._enter_handoff_wait()
            raise StopResponse()
        return result
