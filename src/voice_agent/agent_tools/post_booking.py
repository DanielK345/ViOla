"""Post-booking customer-service tools of AloSMAgent."""

import json
import logging

from livekit.agents import function_tool

from src.voice_agent.session_data import (
    PostBookingSupportState,
)
from src.voice_agent.state_sync import publish_booking_state

logger = logging.getLogger(__name__)




class PostBookingToolsMixin:
    """Driver request, tracking and finishing customer service."""

    def _active_post_booking_support(self) -> PostBookingSupportState | None:
        if self._session_data is None:
            return None
        booking = self._session_data.booking_draft.booking
        support = self._session_data.post_booking_support
        if booking is None or booking.status == "CANCELLED":
            return None
        if support is None:
            support = PostBookingSupportState.for_booking(booking)
            self._session_data.post_booking_support = support
        if support.booking_id != booking.booking_id:
            return None
        return support

    async def _save_and_publish_support(self) -> None:
        if self._session_data is None:
            return
        await self._state_store.save(self._session_data)
        await publish_booking_state(self.session)

    @function_tool()
    async def send_driver_request(self, request: str) -> str:
        """Mock việc chuyển một yêu cầu bổ sung cho tài xế của chuyến vừa đặt.

        Chỉ gọi sau khi khách đã chọn mục một và đã nói rõ nội dung yêu cầu.
        Không dùng câu menu, số thứ tự hoặc suy đoán làm nội dung. Dịch vụ demo
        chỉ ghi nhận yêu cầu trong state của phiên và trả biên nhận thành công.

        Args:
            request: Nội dung nguyên ý khách muốn gửi tài xế, ngắn gọn, tối đa
                240 ký tự; không thêm thông tin khách chưa nói.
        """
        support = self._active_post_booking_support()
        if support is None:
            return json.dumps(
                {"sent": False, "instruction": "Không có chuyến đang hoạt động để gửi yêu cầu."},
                ensure_ascii=False,
            )
        try:
            support.record_driver_request(request)
        except ValueError as exc:
            return json.dumps({"sent": False, "error": str(exc)}, ensure_ascii=False)
        await self._save_and_publish_support()
        return json.dumps(
            {
                "sent": True,
                "booking_id": support.booking_id,
                "request": support.last_driver_request,
                "instruction": "Xác nhận yêu cầu đã được gửi thành công cho tài xế, rồi hỏi khách có cần hỗ trợ thêm không.",
            },
            ensure_ascii=False,
        )

    @function_tool()
    async def track_booking(self, minutes: int) -> str:
        """Mô phỏng hành trình tài xế sau số phút do khách lựa chọn.

        Chỉ gọi sau khi khách chọn mục hai và cung cấp số phút từ một đến ba
        mươi. Mỗi lần gọi giảm ETA và khoảng cách so với snapshot trước đó;
        tuyệt đối không tự tạo dữ liệu theo dõi ngoài kết quả tool.

        Args:
            minutes: Số phút khách muốn tua tiến hành trình mock, từ 1 đến 30.
        """
        support = self._active_post_booking_support()
        if support is None:
            return json.dumps(
                {"tracked": False, "instruction": "Không có chuyến đang hoạt động để theo dõi."},
                ensure_ascii=False,
            )
        try:
            support.advance_tracking(minutes)
        except ValueError as exc:
            return json.dumps({"tracked": False, "error": str(exc)}, ensure_ascii=False)
        await self._save_and_publish_support()
        arrived = support.eta_minutes == 0
        return json.dumps(
            {
                "tracked": True,
                "booking_id": support.booking_id,
                "elapsed_minutes": support.elapsed_minutes,
                "eta_minutes": support.eta_minutes,
                "distance_to_pickup_km": support.distance_to_pickup_km,
                "arrived": arrived,
                "instruction": (
                    "Thông báo tài xế đã đến điểm đón và hỏi khách có cần hỗ trợ thêm không."
                    if arrived
                    else "Đọc đúng ETA và khoảng cách còn lại, rồi hỏi khách có muốn theo dõi tiếp không."
                ),
            },
            ensure_ascii=False,
        )

    @function_tool()
    async def finish_customer_service(self) -> str:
        """Kết thúc hỗ trợ hậu đặt xe và yêu cầu giao diện hiển thị đánh giá.

        Gọi khi khách nói không cần hỗ trợ thêm, muốn kết thúc hoặc dừng cuộc
        gọi sau khi đã đặt thành công. Tool không đăng xuất và không xóa tài
        khoản; nó chỉ phát trạng thái mở popup đánh giá.
        """
        support = self._active_post_booking_support()
        if support is None:
            return json.dumps(
                {"rating_requested": False, "instruction": "Không có chuyến hoàn tất để đánh giá."},
                ensure_ascii=False,
            )
        support.request_rating()
        await self._save_and_publish_support()
        return json.dumps(
            {
                "rating_requested": True,
                "booking_id": support.booking_id,
                "instruction": "Cảm ơn khách và nói rằng bảng đánh giá đang hiển thị trên màn hình.",
            },
            ensure_ascii=False,
        )
