"""Vietnamese prompts the assistant speaks while collecting a booking."""

from __future__ import annotations

from src.core.domain.draft import BookingDraft
from src.core.domain.places import PlaceCandidate
from src.core.domain.types import BookingTarget, VehicleType
from src.core.domain.vehicle import vehicle_spoken_label
from src.core.nlu.confirmation import _REQUIRED_BOOKING_CONFIRMATION_PHRASE


def _target_label(target: BookingTarget) -> str:
    return "điểm đón" if target == "pickup" else "điểm đến"


def _candidate_clarification_prompt(draft: BookingDraft, target: BookingTarget) -> str | None:
    candidates = draft.pickup_candidates if target == "pickup" else draft.destination_candidates
    selected = draft.pickup if target == "pickup" else draft.destination
    query = draft.pickup_query if target == "pickup" else draft.destination_query
    if selected is not None or not candidates or not query:
        return None
    return (
        f"Đã tìm thấy {len(candidates)} địa điểm liên quan đến {query} cho {_target_label(target)} "
        "trong dữ liệu. Vui lòng chọn theo số thứ tự được liệt kê bên dưới."
    )


def _next_required_prompt(draft: BookingDraft) -> str | None:
    # This is the single workflow router. Never prioritize the field that was
    # merely changed most recently over pickup -> destination -> vehicle.
    target = draft.next_required_field()
    if target in {"pickup", "destination"}:
        clarification = _candidate_clarification_prompt(draft, target)
        if clarification is not None:
            return clarification
        return f"Vui lòng cho biết {_target_label(target)}. Nếu muốn đổi, bạn có thể nói lại."
    if target == "vehicle_type":
        return "Vui lòng chọn loại xe theo số thứ tự được liệt kê bên dưới. Nếu muốn đổi, bạn có thể nói lại."
    return None


def _selection_followup(draft: BookingDraft, target: BookingTarget, selected: PlaceCandidate) -> str | None:
    prefix = f"Đã chọn {_target_label(target)} là {selected.display_name}."
    return _acknowledgement_followup(draft, prefix)


def _acknowledgement_followup(draft: BookingDraft, acknowledgement: str) -> str | None:
    prompt = _next_required_prompt(draft)
    return f"{acknowledgement} {prompt}" if prompt is not None else None


def _vehicle_followup(draft: BookingDraft, vehicle_type: VehicleType) -> str | None:
    prefix = f"Đã chọn loại xe là {vehicle_spoken_label(vehicle_type)}."
    return _acknowledgement_followup(draft, prefix)


def _booking_confirmation_prompt(draft: BookingDraft) -> str:
    return (
        f"Đã ghi nhận chuyến xe của bạn đi từ {draft.pickup.display_name}, "
        f"đến {draft.destination.display_name}, {vehicle_spoken_label(draft.vehicle_type)}. "
        f'Hãy kiểm tra lại thông tin và xác nhận đặt xe bằng câu "{_REQUIRED_BOOKING_CONFIRMATION_PHRASE}", '
        "nếu cần sửa đổi thông tin gì thì hãy báo tôi nhé!"
    )
