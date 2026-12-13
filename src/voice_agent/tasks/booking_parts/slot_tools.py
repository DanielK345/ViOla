"""Place and vehicle tools of BookingTask."""

from __future__ import annotations

import json
import logging

from livekit.agents import RunContext, ToolError, function_tool

from src.core.conversation.prompts import (
    _booking_confirmation_prompt,
    _next_required_prompt,
    _selection_followup,
    _target_label,
    _vehicle_followup,
)
from src.core.domain.types import BookingTarget, VehicleType
from src.core.domain.vehicle import vehicle_spoken_label
from src.core.nlu.place_query import is_valid_place_query
from src.core.nlu.place_selection import (
    can_auto_select_place,
)
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.tasks.booking_types import (
    requires_location_clarification,
)

logger = logging.getLogger("src.voice_agent.tasks.booking")


class BookingSlotToolsMixin:
    """Place and vehicle tools of BookingTask."""

    @function_tool()
    async def search_place(
        self,
        context: RunContext[AloSMSessionData],
        target: BookingTarget,
        query: str,
    ) -> str:
        """Tìm địa điểm trong gazetteer demo từ lời nói của khách.

        Gọi sau khi khách cung cấp hoặc sửa điểm đón hay điểm đến. Tool lưu
        candidates vào booking draft. Nếu có một exact match hoặc alias duy
        nhất đáng tin cậy, tool có thể tự chọn; nếu booking đã đủ thông tin,
        tool đồng thời tính lại báo giá và trả về báo giá mới.

        Nếu có nhiều candidate, không tự chọn hoặc suy đoán: giao diện sẽ liệt
        kê các lựa chọn theo chiều dọc; chỉ nói số lượng kết quả và yêu cầu khách
        chọn theo số thứ tự, không đọc toàn bộ danh sách. Sau khi khách chọn, gọi
        select_place bằng place_id. Nếu không tìm
        thấy hoặc transcript có độ tin cậy thấp, yêu cầu khách nói lại hoặc
        nhập địa điểm.

        Không dùng để tính giá cho lộ trình thiếu dữ liệu, chọn loại xe, hoặc
        dùng place_id không có trong kết quả tìm kiếm hiện tại.

        Args:
            target: Trường cần cập nhật; chỉ dùng pickup cho điểm đón hoặc
                destination cho điểm đến.
            query: Các từ về địa điểm khách thực sự vừa nói; không tự thêm
                thông tin khách chưa cung cấp.

        Returns:
            JSON chứa candidates hoặc auto_selected. Có thể kèm quote_refreshed
            và hướng dẫn đọc báo giá mới; tìm thấy địa điểm không có nghĩa là
            đã tạo chuyến.
        """
        context.disallow_interruptions()

        # Validate query to prevent filler words and invalid single-word queries
        if not is_valid_place_query(query):
            context.userdata.record_failure(
                "PLACE_NOT_FOUND",
                f"Địa điểm '{query}' không hợp lệ.",
                fallback_action="repeat_or_text",
            )
            await self._commit(context)
            return f"Thông tin về {_target_label(target)} '{query}' không hợp lệ. Vui lòng nói rõ hơn hoặc nhập tay."

        latest = self._latest_user_message()
        confidence = latest.transcript_confidence if latest is not None else None
        context.userdata.last_asr_confidence = confidence
        candidates = self._places.search(query)
        if requires_location_clarification(
            latest,
            context.userdata.critical_confidence_threshold,
            candidates,
        ):
            context.userdata.record_failure(
                "ASR_LOW_CONFIDENCE",
                "Tổng đài chưa nghe rõ địa điểm quan trọng.",
                fallback_action="repeat_or_text",
            )
            await self._commit(context)
            return "ASR_LOW_CONFIDENCE: Hãy yêu cầu khách nói lại địa điểm hoặc nhập tay."

        draft = self._draft(context)
        had_quote = draft.quote is not None
        if had_quote:
            await self._interrupt_stale_speech(context)
        draft.set_candidates(target, query, candidates)
        if not candidates:
            context.userdata.record_failure(
                "PLACE_NOT_FOUND",
                "Không tìm thấy địa điểm phù hợp.",
                fallback_action="repeat_or_text",
            )
            await self._commit(context)
            prompt = _next_required_prompt(draft)
            return "Không tìm thấy địa điểm trong dữ liệu demo. " + (
                prompt or "Hãy hỏi khách tên địa điểm khác hoặc rõ hơn."
            )
        if can_auto_select_place(candidates):
            selected = draft.select_place(target, candidates[0].place_id)
            refreshed_quote = (
                await self._refresh_quote_after_change(context)
                if draft.pickup is not None and draft.destination is not None and draft.vehicle_type is not None
                else None
            )
            if (
                draft.pickup is not None
                and draft.destination is not None
                and draft.vehicle_type is not None
                and refreshed_quote is None
            ):
                return "Đã cập nhật địa điểm nhưng chưa thể tính lại giá; hãy gọi estimate_fare trước khi xác nhận."
            context.userdata.clear_failure()
            if refreshed_quote is None:
                await self._commit(context)
            acknowledgement = f"Đã chọn {_target_label(target)} là {selected.display_name}."
            spoken_prompt = (
                _booking_confirmation_prompt(draft)
                if refreshed_quote is not None
                else _selection_followup(draft, target, selected) or acknowledgement
            )
            return json.dumps(
                {
                    "target": target,
                    "auto_selected": True,
                    "place_id": selected.place_id,
                    "display_name": selected.display_name,
                    "quote_refreshed": refreshed_quote is not None,
                    "spoken_prompt": spoken_prompt,
                    "instruction": (
                        "Đọc nguyên văn spoken_prompt, bắt đầu bằng xác nhận slot vừa chọn; "
                        "không bỏ qua xác nhận và không hỏi xác nhận candidate lần hai."
                    ),
                },
                ensure_ascii=False,
            )
        context.userdata.clear_failure()
        await self._commit(context)
        return json.dumps(
            {
                "target": target,
                "candidates": [candidate.model_dump() for candidate in candidates],
                "spoken_prompt": _next_required_prompt(draft),
                "instruction": (
                    "Đọc nguyên văn spoken_prompt; không đọc tên hay địa chỉ candidates. "
                    "Danh sách đã được gửi riêng tới giao diện."
                ),
            },
            ensure_ascii=False,
        )

    @function_tool()
    async def select_place(
        self,
        context: RunContext[AloSMSessionData],
        target: BookingTarget,
        place_id: str,
    ) -> str:
        """Chọn và ghi nhận một candidate từ kết quả tìm kiếm hiện tại.

        Chỉ gọi sau khi search_place trả về nhiều candidate và khách đã chọn
        hoặc xác nhận một candidate. place_id phải lấy nguyên văn từ kết quả
        search_place gần nhất cho cùng target; không tự tạo, đoán, dịch hoặc
        dùng place_id cũ.

        Tool cập nhật booking draft. Khi pickup, destination và vehicle_type
        đã đủ, tool tự tính lại báo giá và làm mất hiệu lực báo giá cũ. Phải
        đọc giá mới, không dùng lại giá trước đó. Nếu chưa có candidate, gọi
        search_place trước.

        Args:
            target: Trường địa điểm cần chọn; chỉ dùng pickup hoặc destination.
            place_id: Mã chính xác do search_place trả về cho target hiện tại.

        Returns:
            Thông báo địa điểm đã chọn, có thể kèm báo giá mới. Tool không xác
            nhận khách đặt xe và không tạo booking.
        """
        context.disallow_interruptions()
        draft = self._draft(context)
        had_quote = draft.quote is not None
        if had_quote:
            await self._interrupt_stale_speech(context)
        try:
            selected = draft.select_place(target, place_id)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        refreshed_quote = (
            await self._refresh_quote_after_change(context)
            if draft.pickup is not None and draft.destination is not None and draft.vehicle_type is not None
            else None
        )
        if (
            draft.pickup is not None
            and draft.destination is not None
            and draft.vehicle_type is not None
            and refreshed_quote is None
        ):
            return "Đã xác nhận địa điểm nhưng chưa thể tính lại giá; hãy gọi estimate_fare trước khi xác nhận."
        context.userdata.clear_failure()
        if refreshed_quote is None:
            await self._commit(context)
        acknowledgement = f"Đã chọn {_target_label(target)} là {selected.display_name}."
        if refreshed_quote is not None:
            return _booking_confirmation_prompt(draft)
        return _selection_followup(draft, target, selected) or acknowledgement

    @function_tool()
    async def set_vehicle_type(
        self,
        context: RunContext[AloSMSessionData],
        vehicle_type: VehicleType,
    ) -> str:
        """Cập nhật loại xe mà khách đã chọn trong booking draft.

        Chỉ gọi khi khách nói rõ loại xe thuộc danh mục được hỗ trợ. Nếu pickup
        và destination đã có, tool tính lại báo giá theo loại xe mới và làm mất
        hiệu lực báo giá cũ. Không tự đọc mã enum hoặc tự tính giá.

        Không gọi khi khách chỉ hỏi các loại xe; Supervisor sẽ gọi
        get_vehicle_options. Không tự chọn xe thay khách và không coi việc chọn
        xe là xác nhận đặt chuyến.

        Args:
            vehicle_type: Một trong MOTORBIKE, CAR_4, CAR_7 hoặc LUXURY; truyền
                đúng enum, không truyền tên hiển thị tự do.

        Returns:
            Thông báo loại xe đã chọn, có thể kèm báo giá mới hoặc hướng dẫn
            tiếp tục thu thập dữ liệu nếu chưa đủ điều kiện báo giá.
        """
        context.disallow_interruptions()
        draft = self._draft(context)
        had_quote = draft.quote is not None
        if had_quote:
            await self._interrupt_stale_speech(context)
        draft.set_vehicle_type(vehicle_type)
        refreshed_quote = (
            await self._refresh_quote_after_change(context)
            if draft.pickup is not None and draft.destination is not None and draft.vehicle_type is not None
            else None
        )
        if (
            draft.pickup is not None
            and draft.destination is not None
            and draft.vehicle_type is not None
            and refreshed_quote is None
        ):
            return "Đã cập nhật loại xe nhưng chưa thể tính lại giá; hãy gọi estimate_fare trước khi xác nhận."
        context.userdata.clear_failure()
        if refreshed_quote is None:
            await self._commit(context)
        acknowledgement = f"Đã chọn loại xe là {vehicle_spoken_label(vehicle_type)}."
        if refreshed_quote is not None:
            return _booking_confirmation_prompt(draft)
        return _vehicle_followup(draft, vehicle_type) or acknowledgement

    @function_tool()
    async def mark_vehicle_needs_clarification(
        self,
        context: RunContext[AloSMSessionData],
        query: str,
    ) -> str:
        """Đánh dấu mô tả loại xe đã được nói nhưng chưa ánh xạ chắc chắn.

        Args:
            query: Nguyên văn phần mô tả loại xe mà khách vừa cung cấp.
        """

        context.disallow_interruptions()
        try:
            self._draft(context).mark_vehicle_needs_clarification(query)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        context.userdata.clear_failure()
        await self._commit(context)
        draft = self._draft(context)
        return json.dumps(
            {
                "message": "Loại xe cần được làm rõ.",
                "supported_vehicle_types": ["MOTORBIKE", "CAR_4", "CAR_7", "LUXURY"],
                "next_required_field": draft.next_required_field(),
                "spoken_prompt": _next_required_prompt(draft),
                "instruction": "Đọc nguyên văn spoken_prompt và tuân thủ thứ tự slot.",
            },
            ensure_ascii=False,
        )
