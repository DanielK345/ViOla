"""Typed tool contracts.

``docs/claude-mvp-demo-guide.md`` §7: the LLM only extracts structured data or
proposes an action. LLM text is never an authorization to perform a side
effect, and the model never produces coordinates, candidate ids, prices or
booking ids. Every side effect goes through one of the five tools below with a
validated input and a validated output.

This module holds the *contracts only*. ``viola_api.tools`` holds the
implementation, so the domain layer stays importable without FastAPI.
"""

from __future__ import annotations

from pydantic import Field

from .models import (
    AddressCandidate,
    AddressSlot,
    BookedBy,
    Booking,
    FareQuote,
    HandoffPayload,
    Model,
    QueueEntry,
    RideSchedule,
    VehicleOption,
)

# ── search_address ──────────────────────────────────────────────────────────


class SearchAddressInput(Model):
    query: str = Field(min_length=1, max_length=200)


class SearchAddressOutput(Model):
    """Zero or more candidates.

    Never auto-selects. An empty list means "ask a focused question", and more
    than one means "present the options" — neither is a licence to guess
    (``AGENTS.md``, product invariants).
    """

    candidates: list[AddressCandidate]


# ── list_vehicles ───────────────────────────────────────────────────────────


class ListVehiclesOutput(Model):
    vehicles: list[VehicleOption]


# ── quote_fare ──────────────────────────────────────────────────────────────


class QuoteFareInput(Model):
    pickup: AddressCandidate
    destination: AddressCandidate
    vehicle_id: str = Field(min_length=1)


class QuoteFareOutput(Model):
    quote: FareQuote


# ── create_booking ──────────────────────────────────────────────────────────


class CreateBookingInput(Model):
    """Input for the only tool in the system that creates a ride.

    Slots are passed whole rather than as ids so the server can re-check
    ``confirmed`` itself. A caller cannot assert "this address was confirmed"
    by omitting the evidence.
    """

    call_id: str = Field(min_length=1)
    customer_phone_masked: str
    customer_id: str | None = None
    driver_id: str | None = None
    pickup: AddressSlot
    destination: AddressSlot
    vehicle_id: str = Field(min_length=1)
    #: When the customer wants the car. Absent means immediately, which is what
    #: an operator booking a ride by hand is always doing.
    schedule: RideSchedule | None = None
    booked_by: BookedBy = BookedBy.AI


class CreateBookingOutput(Model):
    booking: Booking
    #: True when the idempotency key matched an existing ride and no second
    #: ride was created. The caller may surface this; it is not an error.
    deduplicated: bool = False


# ── request_handoff ─────────────────────────────────────────────────────────


class RequestHandoffInput(Model):
    payload: HandoffPayload


class RequestHandoffOutput(Model):
    entry: QueueEntry


#: The names the orchestrator is allowed to invoke. Anything else is a bug,
#: not a fallback.
TOOL_NAMES: frozenset[str] = frozenset(
    {
        "search_address",
        "list_vehicles",
        "quote_fare",
        "create_booking",
        "request_handoff",
    }
)
