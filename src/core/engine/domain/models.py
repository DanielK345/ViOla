"""Domain entities and value objects.

Server-side mirror of ``web-v2/src/lib/types.ts``. Field names are Python
``snake_case`` and serialize as ``camelCase`` so the existing TypeScript client
needs no translation layer.

One deliberate divergence: the server's :class:`CallSnapshot` holds
``customer_phone_masked``, not a raw phone. Nothing after authentication needs
the raw number, and session state is exactly the kind of long-lived structure
that leaks into logs and handoff payloads (``AGENTS.md``, PII rules). The client
type still carries ``customerPhone`` in its own memory; CP2 reconciles the two
when conversation state moves to the server.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class Model(BaseModel):
    """Base for every wire model: camelCase out, either name in, no extras."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


# ── Enumerations ────────────────────────────────────────────────────────────


class UserRole(StrEnum):
    CUSTOMER = "customer"
    DRIVER = "driver"
    OPERATOR = "operator"
    ADMIN = "admin"


class DriverAvailability(StrEnum):
    OFFLINE = "OFFLINE"
    AVAILABLE = "AVAILABLE"
    ON_TRIP = "ON_TRIP"


class OperatorShiftStatus(StrEnum):
    OFFLINE = "OFFLINE"
    AVAILABLE = "AVAILABLE"
    BUSY = "BUSY"


class Intent(StrEnum):
    BOOK_RIDE = "BOOK_RIDE"
    FARE_ESTIMATE = "FARE_ESTIMATE"
    TRIP_STATUS = "TRIP_STATUS"
    UNKNOWN = "UNKNOWN"


class CallStatus(StrEnum):
    """Mirrors the core states in ``docs/architecture.md``."""

    IDLE = "IDLE"
    CONNECTING = "CONNECTING"
    GREETING = "GREETING"
    COLLECTING_INTENT = "COLLECTING_INTENT"
    COLLECTING_PICKUP = "COLLECTING_PICKUP"
    CONFIRMING_PICKUP = "CONFIRMING_PICKUP"
    COLLECTING_DESTINATION = "COLLECTING_DESTINATION"
    CONFIRMING_DESTINATION = "CONFIRMING_DESTINATION"
    COLLECTING_SCHEDULE = "COLLECTING_SCHEDULE"
    READY_TO_BOOK = "READY_TO_BOOK"
    EXECUTING_TOOL = "EXECUTING_TOOL"
    COMPLETED = "COMPLETED"
    HANDOFF_PENDING = "HANDOFF_PENDING"
    HUMAN_ACTIVE = "HUMAN_ACTIVE"
    FAILED = "FAILED"


class EndRequest(StrEnum):
    """Where a spoken «kết thúc cuộc gọi» / «hủy chuyến» has got to.

    Deliberately a field rather than a :class:`CallStatus`. Asking "do you
    want to hang up?" does not move the booking anywhere — a customer who says
    no carries on from exactly the question they were on, and a status would
    have thrown that away. It also keeps every existing status consumer
    untouched.

    ``CONFIRMED`` is a request to the client, not a state the server can reach
    on its own: hanging up closes the socket and writes the call log, and both
    of those happen browser-side (``use-call.ts``). The server says goodbye and
    sets this; the client obeys.
    """

    NONE = "NONE"
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"


class ScheduleKind(StrEnum):
    """Now, or a time the customer named."""

    NOW = "NOW"
    LATER = "LATER"


#: How an immediate ride reads back. Agent speech lives in
#: ``src.core.engine.conversation.prompts``; this one string is part of the value object,
#: because a ``RideSchedule`` is not usable without something to show.
SCHEDULE_NOW = "bây giờ"


class SlotKind(StrEnum):
    PICKUP = "pickup"
    DESTINATION = "destination"


class TranscriptRole(StrEnum):
    AGENT = "agent"
    CUSTOMER = "customer"
    OPERATOR = "operator"
    SYSTEM = "system"


class HandoffReason(StrEnum):
    LOW_STT_CONFIDENCE = "LOW_STT_CONFIDENCE"
    LOW_INTENT_CONFIDENCE = "LOW_INTENT_CONFIDENCE"
    REPEATED_RECOGNITION_FAILURE = "REPEATED_RECOGNITION_FAILURE"
    ADDRESS_DISAMBIGUATION_EXHAUSTED = "ADDRESS_DISAMBIGUATION_EXHAUSTED"
    TOOL_FAILURE = "TOOL_FAILURE"
    UNSUPPORTED_REQUEST = "UNSUPPORTED_REQUEST"
    CUSTOMER_REQUESTED = "CUSTOMER_REQUESTED"
    SUSPECTED_INJECTION = "SUSPECTED_INJECTION"
    TURN_LIMIT_EXCEEDED = "TURN_LIMIT_EXCEEDED"


class ResolutionReason(StrEnum):
    """Why the operator closed the handoff.

    Deliberately not ``HandoffReason``: that one records why the *agent* gave
    up, and the two answer different questions. A call the AI escalated for a
    tool failure can still end with the customer hanging up, and a history that
    only kept the first reason could never say so.

    Absent on a ticket closed by booking a ride — the trip is the outcome, and
    a reason column beside it would only invite one to be invented.
    """

    #: The caller left the line. The operator did not choose to end the call.
    CUSTOMER_LEFT = "CUSTOMER_LEFT"
    #: Handled, and no ride was wanted — a fare question answered, a wrong
    #: number, a caller who changed their mind. The work was done; there is
    #: simply no trip at the end of it.
    NO_RIDE_NEEDED = "NO_RIDE_NEEDED"
    #: Anything else, and the note says what. Kept as one open value rather than
    #: a list of guesses: a list nobody can complete pushes real reasons into
    #: whichever label is nearest, and then the label means nothing.
    OTHER = "OTHER"


class QueueStatus(StrEnum):
    WAITING = "WAITING"
    ACCEPTED = "ACCEPTED"
    RESOLVED = "RESOLVED"
    ABANDONED = "ABANDONED"


class VoiceCallStatus(StrEnum):
    IDLE = "IDLE"
    RINGING = "RINGING"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    RECONNECTING = "RECONNECTING"
    ENDED = "ENDED"
    FAILED = "FAILED"


class VoiceCallRecord(Model):
    """Metadata only. Signaling and media are intentionally never stored."""

    call_id: str
    queue_entry_id: str
    initiated_by: Literal["customer", "operator"]
    status: VoiceCallStatus
    started_at: int
    connected_at: int | None = None
    ended_at: int | None = None
    end_reason: str | None = None


class BookingStatus(StrEnum):
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


class CallOutcome(StrEnum):
    AI_COMPLETED = "AI_COMPLETED"
    HITL_COMPLETED = "HITL_COMPLETED"
    FAILED = "FAILED"


class BookedBy(StrEnum):
    AI = "ai"
    OPERATOR = "operator"


# ── Entities ────────────────────────────────────────────────────────────────


class AuthUser(Model):
    id: str
    role: UserRole
    display_name: str
    #: Already masked. The raw number never leaves the auth boundary.
    phone: str | None = None
    employee_id: str | None = None
    #: Opaque session token. Required by the WebSocket gateway; kept in client
    #: memory only, never persisted to ``localStorage``.
    token: str | None = None


class ManagedUser(Model):
    """Safe administration view; password hashes never leave persistence."""

    id: str
    role: UserRole
    display_name: str
    phone: str | None = None
    is_active: bool
    preferred_name: str | None = None
    driver_code: str | None = None
    license_number: str | None = None
    vehicle_plate: str | None = None
    availability: DriverAvailability | None = None
    employee_id: str | None = None
    shift_status: OperatorShiftStatus | None = None
    permissions: dict[str, object] | None = None


class AddressCandidate(Model):
    id: str
    #: Normalized display address returned by the geocoder.
    display_address: str
    ward: str | None = None
    district: str | None = None
    city: str
    lat: float
    lng: float
    #: Geocoder relevance, 0..1, or ``None`` when the provider reports none.
    #: Display only — no guard, threshold or ordering reads it, so a provider
    #: without a score is not a degraded one (ADR 0003).
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class AddressSlot(Model):
    #: What the customer said or typed, before normalization.
    raw: str | None = None
    candidates: list[AddressCandidate] = Field(default_factory=list)
    selected: AddressCandidate | None = None
    #: True only after the customer explicitly accepted the read-back.
    confirmed: bool = False


class TranscriptEntry(Model):
    id: str
    role: TranscriptRole
    #: Stored redacted. See :func:`src.core.engine.domain.pii.redact_text`.
    text: str
    #: Epoch milliseconds.
    at: int
    #: False while the entry is still a partial STT hypothesis.
    final: bool
    #: STT confidence for customer turns, 0..1.
    confidence: float | None = None


class VehicleOption(Model):
    id: str
    label: str
    seats: int
    base_fare: int
    per_km: int


class FareQuote(Model):
    vehicle_id: str
    vehicle_label: str
    currency: Literal["VND"] = "VND"
    amount: int
    distance_km: float
    eta_minutes: int


class RideSchedule(Model):
    """When the customer wants to be picked up.

    ``at_epoch_ms`` is resolved by the server, from the customer's words plus
    the server clock, for the same reason a normalized address is: a wall-clock
    time is a derived value, and a client that could assert one could book a
    ride for a moment the customer never said.

    ``display`` is what the agent reads back and the UI shows — Vietnamese and
    unambiguous about the day, because "8 giờ" said at 21:00 means tomorrow and
    the customer has to hear that before confirming.
    """

    kind: ScheduleKind
    #: Epoch milliseconds of the pickup. Set for ``LATER``, absent for ``NOW``.
    at_epoch_ms: int | None = None
    display: str

    @model_validator(mode="after")
    def _time_matches_kind(self) -> RideSchedule:
        if self.kind is ScheduleKind.LATER and self.at_epoch_ms is None:
            raise ValueError("a scheduled ride needs at_epoch_ms")
        if self.kind is ScheduleKind.NOW and self.at_epoch_ms is not None:
            raise ValueError("an immediate ride has no at_epoch_ms")
        return self


class CallSnapshot(Model):
    call_id: str
    customer_phone_masked: str
    status: CallStatus = CallStatus.IDLE
    intent: Intent = Intent.UNKNOWN
    intent_confidence: float = 0.0
    #: Confidence of the most recent final customer utterance, 0..1.
    last_stt_confidence: float | None = None
    pickup: AddressSlot = Field(default_factory=AddressSlot)
    destination: AddressSlot = Field(default_factory=AddressSlot)
    vehicle_id: str | None = None
    #: None until the customer has been asked when they want the car.
    schedule: RideSchedule | None = None
    fare: FareQuote | None = None
    trip_reference: str | None = None
    recognition_failures: int = 0
    clarification_attempts: int = 0
    #: Turns whose intent could not be classified. A third counter because it
    #: is a third kind of not-understanding: the recogniser heard fine and the
    #: address was never in question — we simply do not yet know what the
    #: customer wants.
    intent_attempts: int = 0
    #: Turns at the scheduling question that carried no readable time.
    schedule_attempts: int = 0
    #: Accepted customer utterances so far — the turn ceiling that bounds a
    #: stuck or abusive call (``src.core.engine.guardrails``). Deliberately not mirrored
    #: on the web client: the server alone enforces the ceiling, and the
    #: client ignores fields it does not declare.
    turns: int = 0
    handoff_reason: HandoffReason | None = None
    #: The agent has *suggested* an operator and is waiting for the answer. Set
    #: when the same request has failed more than twice; the transfer happens
    #: only if the customer says yes. Not a status: the call stays where it was,
    #: so a customer who declines carries on exactly where they left off.
    handoff_offer: HandoffReason | None = None
    #: A spoken request to hang up, waiting for the yes/no that the button
    #: flow has always asked for. Defaults to ``NONE``, so a client that does
    #: not declare the field is unaffected.
    end_request: EndRequest = EndRequest.NONE
    last_error: str | None = None
    started_at: int
    #: Optimistic-concurrency token; bumped on every accepted transition.
    version: int = 0


class HandoffPayload(Model):
    """Versioned handoff contract — see ``docs/architecture.md``, "HITL contract"."""

    schema_version: Literal[1] = 1
    call_id: str
    customer_phone_masked: str
    #: The authenticated customer this call belongs to. An operator taking the
    #: call cannot work it out from the masked phone — that value is not unique
    #: and the raw digits are gone — so the identity travels with the handoff.
    #: Optional, and the version stays 1: a field a client does not declare is
    #: a field it ignores, so no existing consumer breaks.
    customer_id: str | None = None
    reason: HandoffReason
    intent: Intent
    intent_confidence: float
    last_stt_confidence: float | None = None
    pickup: AddressSlot
    destination: AddressSlot
    #: The pickup time the customer already named, if they named one.
    #:
    #: The operator is told about it in ``summary`` — but being told is not the
    #: same as being able to act on it. Without the value here the takeover
    #: screen could only ever book an immediate ride, so a caller who asked for
    #: "8 giờ sáng mai" and then reached a human got a car straight away.
    #:
    #: Carried rather than re-entered for the same reason ``at_epoch_ms`` is
    #: server-resolved: a console that could type a timestamp could book a ride
    #: for a moment nobody said.
    schedule: RideSchedule | None = None
    #: Short Vietnamese summary for the operator.
    summary: str
    #: Redacted transcript up to the handoff cursor.
    transcript: list[TranscriptEntry]
    transcript_cursor: int
    created_at: int


class HandoffOutcome(Model):
    """What the operator actually did with the call.

    ``HandoffPayload`` is what the *agent* knew at the moment it gave up, so it
    is the wrong place to look for the operator's work: the addresses on it may
    be the ambiguous ones the operator then corrected, and it names no car and
    no price. History needs the closing state, so it is recorded separately
    rather than by overwriting what the agent reported.

    Absent on a call that closed without a ride — a caller who hung up leaves a
    history row with a reason and no ticket, which is the honest record.
    """

    booking_id: str
    vehicle_label: str
    fare_amount: int
    pickup_address: str
    destination_address: str
    #: Display name of the operator who closed it, mirroring ``accepted_by``.
    booked_by_operator: str | None = None


class QueueEntry(Model):
    id: str
    call_id: str
    status: QueueStatus
    payload: HandoffPayload
    enqueued_at: int
    accepted_at: int | None = None
    accepted_by: str | None = None
    #: Stable identity used for authorization. ``accepted_by`` is display-only.
    accepted_by_operator_id: str | None = None
    resolved_at: int | None = None
    #: Why the operator closed it. ``None`` while open, and on a ticket closed
    #: by booking a ride.
    resolution_reason: ResolutionReason | None = None
    #: What the operator typed when the reason was ``OTHER``. Free text from
    #: staff, never customer speech, so it is stored as written.
    resolution_note: str | None = None
    #: Set once the takeover screen books. See :class:`HandoffOutcome`.
    outcome: HandoffOutcome | None = None
    #: When the customer hung up, if they did so before the ticket was closed.
    #:
    #: Deliberately not a status. The entry is still the operator's to finish —
    #: they have to record an outcome either way, and a call that reached
    #: «xác nhận đặt xe» before the line dropped may still be worth booking. So
    #: this is a *fact told to the operator*, not a decision made for them.
    #:
    #: Only the explicit end sets it, never a dropped socket: the client
    #: reconnects after a blip, and «khách đã cúp máy» on a caller who is still
    #: there is worse than saying nothing.
    customer_left_at: int | None = None


class Booking(Model):
    id: str
    call_id: str
    customer_phone_masked: str
    customer_id: str | None = None
    driver_id: str | None = None
    pickup: AddressCandidate
    destination: AddressCandidate
    vehicle_label: str
    fare: FareQuote
    #: Defaults to immediate: an operator booking a ride by hand is
    #: taking a call that is happening now.
    schedule: RideSchedule = Field(default_factory=lambda: RideSchedule(kind=ScheduleKind.NOW, display=SCHEDULE_NOW))
    status: BookingStatus
    booked_by: BookedBy
    created_at: int


class CallLogRecord(Model):
    call_id: str
    customer_phone_masked: str
    outcome: CallOutcome
    handoff_reason: HandoffReason | None = None
    duration_seconds: int
    started_at: int
    #: Stored redacted; raw audio is never held.
    transcript: list[TranscriptEntry]
    redacted: bool
    #: Present only when the deployment has recording consent configured.
    recording_available: bool = False
    #: Why the operator closed the handoff, when a human closed it. Separate
    #: from ``handoff_reason`` above, which says why the agent gave up.
    resolution_reason: ResolutionReason | None = None
    resolution_note: str | None = None
    #: Who closed the call — the operator's display name. ``None`` means the
    #: agent finished it alone, which the UI shows as "ViOla". Stored rather
    #: than derived from ``outcome``: a call can be handed to a human and still
    #: end as ``FAILED``, and history has to say which human.
    handled_by: str | None = None
