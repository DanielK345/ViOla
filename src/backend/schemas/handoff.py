from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class HandoffStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    CONNECTED = "connected"
    RESOLVED = "resolved"
    FAILED = "failed"


class HandoffDTO(BaseModel):
    session_id: str = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=500)
    reason_code: str = "UNABLE_TO_CONTINUE"
    summary: str = Field(min_length=1, max_length=4000)
    pending_action: str | None = None
    priority: int = Field(default=50, ge=0, le=100)
    severity: str = "NORMAL"
    queue: str = "GENERAL_OPERATOR"
    requires_immediate_transfer: bool = False


class HandoffResponseDTO(BaseModel):
    handoff_id: str
    session_id: str
    reason: str
    reason_code: str
    summary: str
    pending_action: str | None = None
    priority: int
    severity: str
    queue: str
    requires_immediate_transfer: bool
    status: HandoffStatus
    created_at: datetime
    accepted_at: datetime | None = None
    connected_at: datetime | None = None
    resolved_at: datetime | None = None
    operator_id: str | None = None
    room_name: str | None = None
    context_snapshot: dict[str, object] | None = None
    outcome_json: dict[str, object] | None = None
    customer_left_at: datetime | None = None
    resolution_reason: str | None = None
    resolution_note: str | None = None


class HandoffResolveDTO(BaseModel):
    """How the operator closed the call. Both fields are optional so a bare POST still resolves."""

    reason: Literal[
        "BOOKED",
        "ANSWERED",
        "ESCALATED",
        "CUSTOMER_LEFT",
        "NO_RIDE_NEEDED",
        "OTHER",
    ] | None = None
    note: str | None = Field(default=None, max_length=500)


class BreakDTO(BaseModel):
    on_break: bool


class HandoffAcceptanceDTO(BaseModel):
    handoff_id: str
    status: HandoffStatus
    accepted_at: datetime
    operator_id: str | None = None


class HandoffMessageSendDTO(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class HandoffMessageDTO(BaseModel):
    message_id: str
    handoff_id: str
    role: Literal["customer", "operator"]
    text: str
    created_at: datetime


class HandoffPlaceDTO(BaseModel):
    provider: str = Field(min_length=1, max_length=80)
    provider_place_id: str = Field(min_length=1, max_length=255)
    display_name: str = Field(min_length=1, max_length=500)
    formatted_address: str = Field(default="", max_length=500)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    types: list[str] = Field(default_factory=list, max_length=20)


class HandoffQuoteRequestDTO(BaseModel):
    pickup: HandoffPlaceDTO
    destination: HandoffPlaceDTO
    vehicle_type: Literal["MOTORBIKE", "CAR_4", "CAR_7", "LUXURY"]


class HandoffBookingRequestDTO(BaseModel):
    quote_id: str = Field(min_length=1, max_length=32)
    pickup_place_id: str = Field(min_length=1, max_length=255)
    destination_place_id: str = Field(min_length=1, max_length=255)
    vehicle_type: Literal["MOTORBIKE", "CAR_4", "CAR_7", "LUXURY"]
    pickup_confirmed: bool
    destination_confirmed: bool


class HandoffBookingResponseDTO(BaseModel):
    booking_id: str
    handoff_id: str
    status: str
    eta_minutes: int | None = None
    estimated_fare: int | None = None
    currency: str = "VND"
    schedule: dict[str, object] | None = None
