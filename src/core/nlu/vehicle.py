"""Vehicle type extraction and grounded vehicle selection."""

from __future__ import annotations

import re

from src.core.domain.draft import BookingDraft
from src.core.domain.types import VehicleType
from src.core.domain.vehicle import VEHICLE_TYPE_ORDER
from src.core.nlu.confirmation import _normalize_confirmation
from src.core.nlu.place_selection import _CANDIDATE_NUMBER_TOKENS, _SHORT_CANDIDATE_SELECTION, _surface_is_negated


def extract_vehicle_type(value: str) -> VehicleType | None:
    """Map one explicit supported Vietnamese vehicle phrase without an LLM."""

    normalized = _normalize_confirmation(value)
    if re.search(r"\bxe may\b", normalized):
        return "MOTORBIKE"
    if re.search(r"\b(?:bon|4) cho\b", normalized):
        return "CAR_4"
    if re.search(r"\b(?:bay|7) cho\b", normalized):
        return "CAR_7"
    if re.search(r"\b(?:xe )?(?:cao cap|luxury)\b", normalized):
        return "LUXURY"
    return None


_VEHICLE_SURFACES: dict[VehicleType, tuple[str, ...]] = {
    "MOTORBIKE": ("xe may",),
    "CAR_4": ("xe 4 cho", "xe bon cho", "o to 4 cho", "o to bon cho"),
    "CAR_7": ("xe 7 cho", "xe bay cho", "o to 7 cho", "o to bay cho"),
    "LUXURY": ("xe cao cap", "xe sang"),
}


def grounded_vehicle_selection(draft: BookingDraft, user_text: str) -> VehicleType | None:
    """Resolve one explicit supported vehicle, including numbered vehicle choices."""

    normalized = _normalize_confirmation(user_text)
    ordinal = _SHORT_CANDIDATE_SELECTION.fullmatch(normalized)
    if ordinal is not None and draft.next_required_field() == "vehicle_type":
        index = _CANDIDATE_NUMBER_TOKENS.get(ordinal.group(1))
        if index is None or not 0 <= index < len(VEHICLE_TYPE_ORDER):
            return None
        return VEHICLE_TYPE_ORDER[index]

    matches = {
        vehicle_type
        for vehicle_type, surfaces in _VEHICLE_SURFACES.items()
        if any(surface in normalized and not _surface_is_negated(normalized, surface) for surface in surfaces)
    }
    if len(matches) != 1:
        return None
    selected = next(iter(matches))
    if draft.vehicle_type is not None and draft.vehicle_type == selected:
        return None
    return selected
