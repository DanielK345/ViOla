"""Read-only booking status, knowledge and vehicle option tools of AloSMAgent."""

import json
import logging

from livekit.agents import function_tool

logger = logging.getLogger(__name__)




class StatusToolsMixin:
    """Booking status, FAQ/RAG lookup and vehicle options."""

    @function_tool()
    async def get_booking_status(self) -> str:
        """Đọc trạng thái booking chính thức của cuộc gọi hiện tại.

        Bắt buộc gọi tool này trước khi trả lời khách rằng chuyến đã được tạo,
        đã bị hủy, hoặc trước khi đọc booking_id. Chỉ dựa trên các trường trong
        kết quả tool; không suy đoán từ việc khách đã nhận báo giá, đã nói xác
        nhận, hoặc một tool khác đã chạy.

        Đây là tool chỉ đọc: không tạo chuyến, không hủy chuyến, không sửa
        booking draft và không tạo booking_id. Nếu booking_id là null, phải
        nói rõ rằng chuyến chưa được tạo. Nếu booking đã CANCELLED, không được
        nói chuyến đặt thành công.

        Returns:
            JSON chứa created, booking_id, booking_status,
            confirmation_status, handoff_status, summary và instruction. Làm
            theo instruction trong kết quả khi thông báo trạng thái cho khách.
        """
        if self._session_data is None:
            return json.dumps(
                {
                    "created": False,
                    "booking_id": None,
                    "instruction": "Không có trạng thái phiên; không được nói chuyến đã được tạo.",
                },
                ensure_ascii=False,
            )

        draft = self._session_data.booking_draft
        booking = draft.booking
        return json.dumps(
            {
                "created": booking is not None,
                "booking_id": booking.booking_id if booking else None,
                "booking_status": booking.status if booking else None,
                "confirmation_status": draft.confirmation_status,
                "handoff_status": self._session_data.handoff.status if self._session_data.handoff else None,
                "summary": draft.conversation_summary(),
                "instruction": (
                    "Thông báo chuyến đã được hủy; không được nói đặt thành công."
                    if booking is not None and booking.status == "CANCELLED"
                    else (
                        "Chỉ thông báo đặt thành công và đọc booking_id ở trên."
                        if booking is not None
                        else "Chuyến chưa được tạo; không được phát sinh hoặc suy đoán mã chuyến."
                    )
                ),
            },
            ensure_ascii=False,
        )

    @function_tool()
    async def search_knowledge(self, query: str, top_k: int = 3) -> str:
        """Tra cứu chính sách và câu hỏi thường gặp đã được phê duyệt.

        Gọi khi khách hỏi về chính sách ViOla, hành lý, phụ phí, điều kiện sử
        dụng hoặc thông tin dịch vụ không gắn với một lộ trình cụ thể. Đây là
        tra cứu cục bộ, chỉ đọc, trên policy catalog có phiên bản. Chỉ trả lời
        dựa trên results mà tool cung cấp và nói rõ khi không có kết quả phù
        hợp.

        Không dùng tool này để tính giá hoặc ETA cho một lộ trình, kiểm tra
        trạng thái booking, trả lời dữ liệu thời gian thực, hoặc thay đổi
        booking state. Không tự bịa chính sách khi catalog không có kết quả.

        Args:
            query: Câu hỏi hoặc chủ đề chính sách cần tra cứu, viết ngắn gọn và
                giữ các điều kiện quan trọng mà khách đã nêu.
            top_k: Số kết quả tối đa cần lấy; truyền số nguyên từ 1 đến 3. Mặc
                định là 3 và không cần tăng quá giới hạn này.

        Returns:
            JSON chứa found, catalog_version, results với content, source,
            citation_id, score và effective_at, cùng instruction về cách trả
            lời. Chỉ đọc nội dung phù hợp trong results.
        """
        normalized_query = query.strip()
        if not normalized_query:
            return json.dumps(
                {"found": False, "results": [], "reason": "EMPTY_QUERY"},
                ensure_ascii=False,
            )
        bounded_top_k = max(1, min(int(top_k), 3))
        results = await self._knowledge_service.retrieve(normalized_query, top_k=bounded_top_k)
        catalog_version = self._knowledge_service.retriever.catalog.catalog_version
        return json.dumps(
            {
                "found": bool(results),
                "catalog_version": catalog_version,
                "results": [
                    {
                        "content": item["content"],
                        "source": item["source"],
                        "citation_id": item["citation_id"],
                        "score": item["score"],
                        "effective_at": (
                            item["effective_at"].isoformat()
                            if hasattr(item["effective_at"], "isoformat")
                            else item["effective_at"]
                        ),
                    }
                    for item in results
                ],
                "instruction": (
                    "Chỉ trả lời dựa trên results và nói rõ khi không có kết quả."
                    if results
                    else (
                        "Hãy nói rõ: Dạ, hiện tại tôi chưa tìm thấy thông tin chính sách đã được xác minh "
                        "cho yêu cầu này trong hệ thống. Nếu cần hỗ trợ thêm, hãy liên hệ tổng đài viên; "
                        "không được suy đoán hoặc tự tạo chính sách."
                    )
                ),
            },
            ensure_ascii=False,
        )

    @function_tool()
    async def get_vehicle_options(self) -> str:
        """Liệt kê các loại xe và sức chứa hành lý trong pricing catalog.

        Gọi khi khách hỏi ViOla có những loại xe nào, mỗi loại chở được bao
        nhiêu người hoặc bao nhiêu hành lý. Đây là tra cứu catalog chỉ đọc; đọc
        tên hiển thị, sức chứa và hành lý từ kết quả, không tự bổ sung thông tin
        ngoài catalog.

        Tool này không tính giá cho lộ trình, không chọn hoặc cập nhật loại xe
        trong booking draft, không tạo booking và không thay thế
        BookingTask.estimate_fare. Khi khách muốn đặt hoặc đổi loại xe, tiếp
        tục quy trình đặt xe bằng start_booking.

        Returns:
            JSON chứa catalog_version, region, pricing_status, currency và
            options. Mỗi option có vehicle_type, display_name, capacity và
            luggage_capacity. Không đọc mã vehicle_type cho khách nếu không cần.
        """
        catalog = self._pricing_service.catalog
        return json.dumps(
            {
                "catalog_version": catalog.version,
                "region": catalog.region,
                "pricing_status": catalog.status,
                "currency": catalog.currency,
                "options": [
                    {
                        "vehicle_type": vehicle_type,
                        "display_name": vehicle.display_name,
                        "capacity": vehicle.capacity,
                        "luggage_capacity": vehicle.luggage_capacity,
                    }
                    for vehicle_type, vehicle in catalog.vehicles.items()
                ],
                "instruction": (
                    "Đọc display_name, sức chứa và hành lý; không đọc mã vehicle_type. "
                    "Muốn biết giá cho một lộ trình thì phải bắt đầu quy trình đặt xe."
                ),
            },
            ensure_ascii=False,
        )
