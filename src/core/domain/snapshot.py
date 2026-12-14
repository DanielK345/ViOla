"""Booking snapshot v2: the contract between the worker, the widget and the ops console.

The worker publishes one snapshot per state change on the LiveKit topic
``alosm.booking_state.v2``. The widget and the console only render it; they never
infer booking state on their own. ``contracts/alosm.booking_state.v2.schema.json``
is generated from these models and checked by a test, so a change here that is not
mirrored in the committed schema fails CI.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.domain.failure import HandoffState, VoiceFailure
from src.core.domain.quote import BookingResult
from src.core.domain.schedule import RideSchedule
from src.core.domain.support import PostBookingSupportState
from src.core.domain.types import BookingField, VehicleType

SNAPSHOT_TOPIC_V2 = "alosm.booking_state.v2"
SNAPSHOT_VERSION = 2

SnapshotStatus = Literal[
    "IDLE",
    "COLLECTING",
    "QUOTED",
    "AWAITING_CONFIRMATION",
    "BOOKED",
    "HANDOFF",
    "ENDED",
]
SnapshotIntent = Literal["BOOK_RIDE", "FARE_ESTIMATE", "TRIP_STATUS", "UNKNOWN"]


class PlaceView(BaseModel):
    """A place as the widget and the map see it. Coordinates are optional because the
    legacy gazetteer has none; the engine path always fills them."""

    model_config = ConfigDict(extra="forbid")

    place_id: str
    display_name: str
    address: str
    provider: str
    city: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


class AddressSlot(BaseModel):
    """One end of the trip. ``confirmed`` means the customer picked a candidate."""

    model_config = ConfigDict(extra="forbid")

    raw: str | None = None
    candidates: list[PlaceView] = Field(default_factory=list)
    selected: PlaceView | None = None
    confirmed: bool = False


class VehicleOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: VehicleType
    display_name: str
    subtitle: str


class VehicleSlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str | None = None
    options: list[VehicleOption] = Field(default_factory=list)
    selected: VehicleType | None = None


class QuoteView(BaseModel):
    """Fare shown to the customer. ``fingerprint`` binds a confirmation to this exact quote."""

    model_config = ConfigDict(extra="forbid")

    quote_id: str
    amount: int = Field(ge=0)
    currency: str
    distance_km: float = Field(ge=0)
    eta_minutes: int = Field(ge=0)
    fingerprint: str
    expires_at: str | None = None  # engine estimates carry no expiry
    estimated: bool


class BookingSnapshotV2(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[2] = SNAPSHOT_VERSION
    session_id: str
    revision: int = Field(ge=0)  # shared with the optimistic lock of the persisted state
    status: SnapshotStatus = "IDLE"
    intent: SnapshotIntent = "UNKNOWN"
    pickup: AddressSlot = Field(default_factory=AddressSlot)
    dropoff: AddressSlot = Field(default_factory=AddressSlot)
    schedule: RideSchedule | None = None
    vehicle: VehicleSlot = Field(default_factory=VehicleSlot)
    quote: QuoteView | None = None
    booking: BookingResult | None = None
    handoff: HandoffState | None = None
    #: The agent has suggested an operator and is waiting for yes or no. The
    #: widget shows "Chuyển / Thử lại"; the value is the reason it would be
    #: transferred under. None the rest of the time.
    handoff_offer: str | None = None
    support: PostBookingSupportState | None = None
    failure: VoiceFailure | None = None
    next_required_field: BookingField | None = None
    cancellation_confirmation_pending: bool = False
    recovered: bool = False
