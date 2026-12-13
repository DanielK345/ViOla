"""Quote, confirmation and booking-creation tools of BookingTask."""

from __future__ import annotations

import logging

from livekit.agents import RunContext, ToolError, function_tool

from src.core.conversation.prompts import (
    _booking_confirmation_prompt,
)
from src.core.domain.support import PostBookingSupportState, post_booking_menu_message
from src.core.nlu.change_detection import (
    has_booking_change_intent,
)
from src.core.nlu.confirmation import (
    has_additional_driver_request,
    is_explicit_confirmation,
)
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.tasks.booking_types import (
    BookingOutcome,
)

logger = logging.getLogger("src.voice_agent.tasks.booking")


class BookingCommitToolsMixin:
    """Quote, confirmation and booking-creation tools of BookingTask."""

    @function_tool()
    async def estimate_fare(self, context: RunContext[AloSMSessionData]) -> str:
        """Tính báo giá cho booking draft đủ thông tin và yêu cầu xác nhận.

        Chỉ gọi khi draft có pickup, destination và vehicle_type hợp lệ. Tool
        tạo hoặc dùng lại báo giá phù hợp, chuyển draft sang awaiting
        confirmation, rồi trả về prompt đọc lại điểm đón, điểm đến, loại xe và
        câu xác nhận được khuyến nghị.

        Không gọi khi còn thiếu trường; hãy dùng search_place, select_place
        hoặc set_vehicle_type. Không tự tính, làm tròn hay đoán giá/ETA. Báo
        giá không có nghĩa là chuyến đã tạo và không thay thế xác nhận rõ ràng.

        Returns:
            Prompt hướng dẫn khách xác nhận riêng, không gộp yêu cầu đổi slot
            hoặc yêu cầu thêm cho tài xế vào cùng lượt xác nhận.
        """
        context.disallow_interruptions()
        draft = self._draft(context)
        if (
            draft.quote is not None
            and draft.confirmation_status == "awaiting"
            and draft.confirmation_fingerprint == draft.quote.fingerprint
        ):
            return _booking_confirmation_prompt(draft)
        self._require_durable_state(context)
        try:
            quote = await self._quotes.estimate(
                user_id=context.userdata.user_id,
                app_session_id=context.userdata.app_session_id,
                draft=draft,
            )
            draft.set_quote(quote)
            # Awaiting-confirmation is a business invariant, not an optional
            # second LLM tool choice. Keeping quote creation and confirmation
            # preparation atomic prevents a valid spoken confirmation from
            # failing when the model narrates the quote without calling another
            # tool first.
            draft.request_confirmation()
        except ValueError as exc:
            context.userdata.record_failure(
                "QUOTE_UNAVAILABLE",
                "Chưa thể tạo báo giá từ thông tin hiện tại.",
                fallback_action="retry",
            )
            await self._commit(context)
            raise ToolError(str(exc)) from exc
        context.userdata.clear_failure()
        await self._commit(context)
        return _booking_confirmation_prompt(draft)

    @function_tool()
    async def confirm_booking(self, context: RunContext[AloSMSessionData]) -> str:
        """Ghi nhận xác nhận đặt chuyến rõ ràng từ câu mới nhất của khách.

        Chỉ gọi sau khi khách đã được báo đầy đủ thông tin và câu mới nhất có
        ít nhất bốn từ, đồng thời thể hiện rõ ý định xác nhận đặt xe. Lỗi ASR
        đã biết “đập xe” được sửa deterministic trước khi phân loại.

        Yêu cầu đổi slot và yêu cầu thêm cho tài xế được ưu tiên trước
        confirmation. Không gọi cho câu hỏi về giá hoặc câu ngắn, mơ hồ
        hoặc sự đồng ý mơ hồ không nói rõ việc đặt chuyến. Tool này chỉ ghi
        nhận confirmation, chưa tạo booking. Nếu thành công, bắt buộc gọi
        create_booking.

        Returns:
            Thông báo xác nhận đã ghi nhận và hướng dẫn gọi create_booking.
            Nếu điều kiện chưa đúng, tool báo lỗi và không được coi booking đã
            xác nhận.
        """
        context.disallow_interruptions()
        latest = self._latest_user_message()
        latest_user_text = latest.text_content if latest is not None else ""
        draft = self._draft(context)
        if has_booking_change_intent(draft, latest_user_text):
            raise ToolError("LATEST_USER_MESSAGE_REQUESTS_BOOKING_CHANGE")
        if has_additional_driver_request(latest_user_text):
            raise ToolError("LATEST_USER_MESSAGE_CONTAINS_ADDITIONAL_DRIVER_REQUEST")
        if not is_explicit_confirmation(latest_user_text):
            raise ToolError("LATEST_USER_MESSAGE_IS_NOT_EXPLICIT_BOOKING_CONFIRMATION")
        existing_booking = draft.booking
        if existing_booking is not None and existing_booking.status != "CANCELLED":
            return f"Chuyến xe đã được đặt thành công với mã {existing_booking.booking_id}. Không tạo thêm chuyến mới."
        if draft.confirmation_status == "confirmed":
            if draft.quote is None or draft.confirmation_fingerprint != draft.quote.fingerprint:
                raise ToolError("BOOKING_CONTEXT_CHANGED")
            context.userdata.clear_failure()
            return "Khách đã xác nhận rõ ràng; có thể gọi create_booking."
        try:
            draft.confirm()
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        context.userdata.clear_failure()
        await self._commit(context)
        return "Khách đã xác nhận rõ ràng; có thể gọi create_booking."

    @function_tool(on_duplicate="confirm")
    async def create_booking(self, context: RunContext[AloSMSessionData]) -> None:
        """Tạo booking demo sau khi draft đã được xác nhận hợp lệ.

        Chỉ gọi sau khi confirm_booking thành công trong cùng quy trình và
        draft có pickup, destination, vehicle_type cùng báo giá hợp lệ. Đây là
        thao tác ghi dữ liệu cuối cùng: không gọi để xem trước giá, khi khách
        mới đồng ý mơ hồ, hoặc để lặp lại một kết quả không xác định.

        Tool idempotent theo cơ chế duplicate của LiveKit. Khi thành công,
        BookingTask hoàn tất với BookingOutcome status=created; kết quả trực
        tiếp là None và Supervisor nhận outcome chứa booking_id để thông báo.
        Nếu lỗi không xác định, không tự tạo chuyến lần nữa.

        Returns:
            Không trả nội dung hội thoại trực tiếp khi thành công; việc thông
            báo dựa trên BookingOutcome do task trả về.
        """
        # A confirmed write must finish deterministically even if the caller speaks
        # while this very short demo operation is being committed.
        context.disallow_interruptions()
        draft = self._draft(context)
        existing_booking = draft.booking
        if existing_booking is None or existing_booking.status == "CANCELLED":
            self._require_durable_state(context)
        async with context.with_filler(
            "Đang hoàn tất đặt chuyến, bạn chờ một chút nhé.",
            delay=0.8,
        ):
            try:
                booking = await self._bookings.create(
                    user_id=context.userdata.user_id,
                    app_session_id=context.userdata.app_session_id,
                    draft=draft,
                )
                draft.set_booking(booking)
                context.userdata.lifecycle_status = "completed"
            except ValueError as exc:
                raise ToolError(str(exc)) from exc
            except Exception as exc:
                logger.exception("failed to create booking handoff session=%s", context.userdata.app_session_id)
                context.userdata.record_failure(
                    "BOOKING_RESULT_UNKNOWN",
                    "Chưa xác định được kết quả tạo chuyến; không tự động tạo lại.",
                    retryable=False,
                    fallback_action="handoff",
                )
                await self._commit(context)
                raise ToolError("BOOKING_RESULT_UNKNOWN") from exc
            context.userdata.clear_failure()
            context.userdata.post_booking_support = PostBookingSupportState.for_booking(booking)
            await self._commit(context)
        outcome = BookingOutcome(
            status="created",
            booking=booking,
            message=post_booking_menu_message(
                booking.booking_id,
                booking.estimated_fare,
                booking.currency,
            ),
        )
        if not self.done():
            self.complete(outcome)
        return None
