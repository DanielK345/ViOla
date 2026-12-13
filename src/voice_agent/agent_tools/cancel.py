"""Two-step booking cancellation tool of AloSMAgent."""

import json
import logging
from typing import Literal

from livekit.agents import function_tool

from src.voice_agent.session_data import (
    PostBookingSupportState,
)
from src.voice_agent.state_sync import publish_booking_state

logger = logging.getLogger(__name__)

logger = logging.getLogger("src.voice_agent.agent")



class CancelToolsMixin:
    """The cancel_booking tool."""

    @function_tool()
    async def cancel_booking(
        self,
        reason: str,
        confirmation_decision: Literal["request", "confirm", "decline"] = "request",
    ) -> str:
        """Yêu cầu xác nhận hoặc thực hiện hủy một chuyến đã được tạo.

        Chỉ dùng cho chuyến có booking_id trong cuộc gọi hiện tại. Không dùng
        để dừng booking draft chưa tạo chuyến; BookingTask sẽ trả về
        abandoned.

        Luồng gồm hai bước: lần đầu gọi với request để yêu cầu xác nhận; chỉ
        gọi lại với confirm sau khi khách xác nhận rõ ràng bằng lời nói hoặc
        nút trên giao diện. Nếu khách từ chối, dùng decline. Không gọi confirm
        cho câu hỏi về giá, đồng ý thông tin khác, “đúng rồi”, “ừ” hoặc quyết
        định hủy còn mơ hồ.

        Args:
            reason: Lý do hủy do khách cung cấp, viết ngắn gọn; không tự bịa.
            confirmation_decision: request để bắt đầu hoặc tiếp tục hỏi,
                confirm chỉ sau xác nhận hủy rõ ràng, hoặc decline khi khách từ
                chối.

        Returns:
            JSON chứa cancelled, confirmation_required, booking_id và
            instruction tiếp theo. Chỉ khi cancelled=true mới được nói chuyến
            đã hủy thành công.
        """

        if self._session_data is None or self._session_data.booking_draft.booking is None:
            return json.dumps(
                {"cancelled": False, "confirmation_required": False, "instruction": "Không có chuyến đã tạo để hủy."},
                ensure_ascii=False,
            )

        draft = self._session_data.booking_draft
        booking = draft.booking
        assert booking is not None
        if booking.status == "CANCELLED":
            return json.dumps(
                {
                    "cancelled": False,
                    "already_cancelled": True,
                    "booking_id": booking.booking_id,
                    "instruction": "Chuyến này đã được hủy trước đó.",
                },
                ensure_ascii=False,
            )

        pending = draft.cancellation_confirmation_booking_id == booking.booking_id
        if not pending:
            draft.request_cancellation_confirmation()
            await self._state_store.save(self._session_data)
            await publish_booking_state(self.session)
            return json.dumps(
                {
                    "cancelled": False,
                    "confirmation_required": True,
                    "booking_id": booking.booking_id,
                    "instruction": "Chưa hủy chuyến. Hãy hỏi khách xác nhận bằng lời nói hoặc nút xác nhận trên giao diện.",
                },
                ensure_ascii=False,
            )

        if confirmation_decision == "decline":
            draft.clear_cancellation_confirmation()
            await self._state_store.save(self._session_data)
            await publish_booking_state(self.session)
            return json.dumps(
                {
                    "cancelled": False,
                    "confirmation_required": False,
                    "booking_id": booking.booking_id,
                    "instruction": "Khách đã từ chối hủy; giữ nguyên chuyến.",
                },
                ensure_ascii=False,
            )

        if confirmation_decision != "confirm":
            return json.dumps(
                {
                    "cancelled": False,
                    "confirmation_required": True,
                    "booking_id": booking.booking_id,
                    "instruction": "Chưa có xác nhận hủy. Hãy tiếp tục hỏi hoặc chờ khách bấm nút xác nhận.",
                },
                ensure_ascii=False,
            )

        try:
            cancelled = await self._bookings.cancel(
                booking_id=booking.booking_id,
                user_id=self._session_data.user_id,
                app_session_id=self._session_data.app_session_id,
            )
        except Exception:
            logger.exception("failed to cancel booking id=%s", booking.booking_id)
            return json.dumps(
                {"cancelled": False, "booking_id": booking.booking_id, "instruction": "Hủy chuyến chưa thành công."},
                ensure_ascii=False,
            )
        if cancelled is None:
            return json.dumps(
                {
                    "cancelled": False,
                    "booking_id": booking.booking_id,
                    "instruction": "Không tìm thấy chuyến thuộc phiên này.",
                },
                ensure_ascii=False,
            )
        support = self._session_data.post_booking_support or PostBookingSupportState.for_booking(cancelled)
        support.request_restart()
        self._session_data.post_booking_support = support
        self._session_data.lifecycle_status = "cancelled"
        draft.mark_booking_cancelled(cancelled)
        await self._state_store.save(self._session_data)
        await publish_booking_state(self.session)
        return json.dumps(
            {
                "cancelled": True,
                "booking_id": cancelled.booking_id,
                "status": cancelled.status,
                "instruction": "Thông báo ngắn gọn rằng chuyến đã được hủy thành công.",
            },
            ensure_ascii=False,
        )
