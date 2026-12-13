"""Literal types shared by the booking domain."""

from __future__ import annotations

from typing import Literal

BookingTarget = Literal["pickup", "destination"]


BookingField = Literal["pickup", "destination", "vehicle_type"]


BookingSlotStatus = Literal["missing", "needs_clarification", "resolved"]


VehicleType = Literal["MOTORBIKE", "CAR_4", "CAR_7", "LUXURY"]


ConfirmationStatus = Literal["not_requested", "awaiting", "confirmed"]


PostBookingStage = Literal["menu", "driver_request_sent", "tracking", "rating_requested", "restart_requested"]


FailureCode = Literal[
    "ASR_LOW_CONFIDENCE",
    "STT_UNAVAILABLE",
    "LLM_UNAVAILABLE",
    "TTS_UNAVAILABLE",
    "PLACE_NOT_FOUND",
    "QUOTE_UNAVAILABLE",
    "BOOKING_RESULT_UNKNOWN",
    "SESSION_RECOVERY_FAILED",
    "STATE_CONFLICT",
    "HANDOFF_REQUIRED",
]


FallbackAction = Literal["repeat_or_text", "retry", "handoff", "none"]


SessionLifecycle = Literal["active", "completed", "cancelled"]
