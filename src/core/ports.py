"""Ports from the booking core to the host app.

The core never calls a provider, database or LiveKit directly. In this repo the
adapters live in ``src/backend/services``; when the assistant is embedded in a host
app, only the adapters change.
"""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from src.core.domain.draft import BookingDraft
from src.core.domain.places import PlaceCandidate
from src.core.domain.quote import BookingResult, QuoteSnapshot
from src.core.domain.snapshot import BookingSnapshotV2

# The quote is signed and fingerprinted by the pricing service; confirmation checks both.
SignedQuote = QuoteSnapshot


class LatLng(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class RouteEstimate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    distance_km: float = Field(ge=0)
    duration_minutes: int = Field(ge=0)
    polyline: str | None = None


class TripStatus(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    booking_id: str
    status: str
    eta_minutes: int | None = Field(default=None, ge=0)
    distance_to_pickup_km: float | None = Field(default=None, ge=0)


class HandoffPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: str
    reason_code: str
    summary: str = Field(max_length=1000)
    snapshot_revision: int = Field(ge=0)
    urgency: Literal["normal", "emergency"] = "normal"


class QueueTicket(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    handoff_id: str
    position: int | None = Field(default=None, ge=0)


@runtime_checkable
class PlaceService(Protocol):
    async def search(self, query: str, near: LatLng | None = None) -> list[PlaceCandidate]: ...


@runtime_checkable
class RouteService(Protocol):
    async def route(self, origin: LatLng, destination: LatLng) -> RouteEstimate: ...


@runtime_checkable
class QuoteService(Protocol):
    async def quote(self, draft: BookingDraft) -> SignedQuote: ...


@runtime_checkable
class BookingService(Protocol):
    async def create(self, quote: SignedQuote, idempotency_key: str) -> BookingResult: ...


@runtime_checkable
class TripService(Protocol):
    async def status(self, booking_id: str) -> TripStatus: ...


@runtime_checkable
class HandoffQueue(Protocol):
    async def enqueue(self, payload: HandoffPayload) -> QueueTicket: ...


@runtime_checkable
class ConversationSink(Protocol):
    """Where the core's output goes: the voice channel and the snapshot topic."""

    async def say(self, text: str) -> None: ...

    async def publish(self, snapshot: BookingSnapshotV2) -> None: ...
