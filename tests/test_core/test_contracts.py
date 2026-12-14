"""Contract tests for snapshot v2, UI commands and ports (Phase 2.0)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.export_contract_schemas import CONTRACTS, build_schemas
from src.core.commands import COMMAND_METHODS, BookingConfirm, SlotChoose, TextInput, parse_command
from src.core.domain.draft import BookingDraft
from src.core.domain.failure import HandoffState
from src.core.domain.places import PlaceCandidate
from src.core.domain.quote import BookingResult, QuoteSnapshot
from src.core.domain.schedule import RideSchedule
from src.core.domain.snapshot import SNAPSHOT_TOPIC_V2, BookingSnapshotV2
from src.core.domain.snapshot_builder import snapshot_from_draft
from src.core.ports import (
    BookingService,
    ConversationSink,
    HandoffPayload,
    HandoffQueue,
    LatLng,
    PlaceService,
    QueueTicket,
    QuoteService,
    RouteEstimate,
    RouteService,
    TripService,
    TripStatus,
)


def _place(place_id: str, name: str) -> PlaceCandidate:
    return PlaceCandidate(place_id=place_id, display_name=name, address=f"{name}, Hà Nội", provider="test")


def _quote(draft: BookingDraft) -> QuoteSnapshot:
    return QuoteSnapshot(
        quote_id="q-1",
        pickup_place_id=draft.pickup.place_id,
        destination_place_id=draft.destination.place_id,
        vehicle_type="CAR_4",
        fare_amount=120_000,
        distance_km=8.5,
        eta_minutes=6,
        expires_at="2030-01-01T00:00:00+07:00",
    )


@pytest.mark.parametrize("name", sorted(build_schemas()))
def test_committed_schema_matches_models(name: str) -> None:
    committed = json.loads((CONTRACTS / name).read_text(encoding="utf-8"))
    assert committed == build_schemas()[name], "run: python scripts/export_contract_schemas.py"


def test_topic_is_versioned_separately_from_v1() -> None:
    assert SNAPSHOT_TOPIC_V2 == "alosm.booking_state.v2"


def test_empty_draft_is_idle_and_roundtrips() -> None:
    snapshot = snapshot_from_draft(BookingDraft(), session_id="s-1")
    assert snapshot.status == "IDLE"
    assert snapshot.pickup.confirmed is False and snapshot.dropoff.confirmed is False
    assert [option.value for option in snapshot.vehicle.options] == ["MOTORBIKE", "CAR_4", "CAR_7", "LUXURY"]
    assert BookingSnapshotV2.model_validate_json(snapshot.model_dump_json()) == snapshot


def test_status_follows_the_booking_lifecycle() -> None:
    draft = BookingDraft(pickup_query="vinuni")
    assert snapshot_from_draft(draft, session_id="s").status == "COLLECTING"

    draft = BookingDraft(pickup=_place("a", "VinUni"), destination=_place("b", "Hồ Gươm"), vehicle_type="CAR_4")
    draft.quote = _quote(draft)
    snapshot = snapshot_from_draft(draft, session_id="s")
    assert snapshot.status == "QUOTED"
    assert snapshot.quote is not None and snapshot.quote.fingerprint == draft.quote.fingerprint
    assert snapshot.quote.amount == 120_000

    draft.request_confirmation()
    assert snapshot_from_draft(draft, session_id="s").status == "AWAITING_CONFIRMATION"

    draft.booking = BookingResult(
        booking_id="b-1", status="SEARCHING_DRIVER", estimated_fare=120_000, currency="VND", eta_minutes=6
    )
    assert snapshot_from_draft(draft, session_id="s").status == "BOOKED"
    handoff = HandoffState(handoff_id="h-1", reason_code="USER_REQUEST")
    assert snapshot_from_draft(draft, session_id="s", handoff=handoff).status == "HANDOFF"
    assert snapshot_from_draft(draft, session_id="s", ended=True).status == "ENDED"


def test_destination_is_published_as_dropoff() -> None:
    draft = BookingDraft(destination_query="hồ gươm", destination=_place("b", "Hồ Gươm"))
    draft.destination_candidates = [_place("b", "Hồ Gươm"), _place("c", "Hồ Tây")]
    snapshot = snapshot_from_draft(draft, session_id="s")
    assert snapshot.dropoff.raw == "hồ gươm"
    assert snapshot.dropoff.selected is not None and snapshot.dropoff.selected.place_id == "b"
    assert [candidate.place_id for candidate in snapshot.dropoff.candidates] == ["b", "c"]
    assert "destination" not in snapshot.model_dump()


def test_snapshot_rejects_unknown_fields_and_wrong_version() -> None:
    payload = snapshot_from_draft(BookingDraft(), session_id="s").model_dump(mode="json")
    with pytest.raises(ValidationError):
        BookingSnapshotV2.model_validate({**payload, "surprise": 1})
    with pytest.raises(ValidationError):
        BookingSnapshotV2.model_validate({**payload, "version": 1})


def test_schedule_requires_an_offset_for_scheduled_pickups() -> None:
    assert RideSchedule().kind == "now"
    assert RideSchedule(kind="scheduled", pickup_at="2030-01-01T09:00:00+07:00").pickup_at
    with pytest.raises(ValidationError):
        RideSchedule(kind="scheduled")
    with pytest.raises(ValidationError):
        RideSchedule(kind="scheduled", pickup_at="2030-01-01T09:00:00")
    with pytest.raises(ValidationError):
        RideSchedule(kind="now", pickup_at="2030-01-01T09:00:00+07:00")


def test_every_command_method_is_registered_and_parses() -> None:
    samples: dict[str, dict[str, object]] = {
        "text.input": {"text": "đón tôi ở VinUni"},
        "tts.cancel": {},
        "slot.choose": {"slot": "pickup", "place_id": "p-1"},
        "slot.confirm": {"slot": "dropoff"},
        "slot.reject": {"slot": "dropoff"},
        "vehicle.choose": {"vehicle_type": "CAR_7"},
        "schedule.choose": {"kind": "scheduled", "pickup_at": "2030-01-01T09:00:00+07:00"},
        "booking.confirm": {"quote_fingerprint": "abc"},
        "handoff.request": {"reason": "muốn gặp người"},
        "handoff.accept_offer": {},
        "handoff.decline_offer": {},
        "handoff.cancel": {},
        "session.end": {},
    }
    assert set(samples) == set(COMMAND_METHODS)
    for method, payload in samples.items():
        assert parse_command(method, payload).method == method


def test_rpc_method_name_overrides_the_payload() -> None:
    command = parse_command("text.input", json.dumps({"method": "session.end", "text": "xin chào"}))
    assert isinstance(command, TextInput) and command.text == "xin chào"


def test_commands_reject_bad_input() -> None:
    with pytest.raises(ValidationError):
        parse_command("unknown.method", {})
    with pytest.raises(ValidationError):
        parse_command("text.input", {"text": ""})
    with pytest.raises(ValidationError):
        parse_command("slot.choose", {"slot": "destination", "place_id": "p"})
    with pytest.raises(ValidationError):
        parse_command("booking.confirm", {})
    with pytest.raises(ValidationError):
        parse_command("slot.choose", {"slot": "pickup", "place_id": "p", "extra": 1})
    assert isinstance(parse_command("slot.choose", {"slot": "pickup", "place_id": "p"}), SlotChoose)
    assert isinstance(parse_command("booking.confirm", '{"quote_fingerprint":"f"}'), BookingConfirm)


class _FakeHost:
    """One object that satisfies every port, the way a host-app adapter would."""

    async def search(self, query: str, near: LatLng | None = None) -> list[PlaceCandidate]:
        return [_place("p", query)]

    async def route(self, origin: LatLng, destination: LatLng) -> RouteEstimate:
        return RouteEstimate(distance_km=1.0, duration_minutes=3)

    async def quote(self, draft: BookingDraft) -> QuoteSnapshot:
        return _quote(draft)

    async def create(self, quote: QuoteSnapshot, idempotency_key: str) -> BookingResult:
        return BookingResult(
            booking_id=idempotency_key,
            status="SEARCHING_DRIVER",
            estimated_fare=quote.fare_amount,
            currency=quote.currency,
            eta_minutes=quote.eta_minutes,
        )

    async def status(self, booking_id: str) -> TripStatus:
        return TripStatus(booking_id=booking_id, status="SEARCHING_DRIVER")

    async def enqueue(self, payload: HandoffPayload) -> QueueTicket:
        return QueueTicket(handoff_id=f"h-{payload.session_id}")

    async def say(self, text: str) -> None: ...

    async def publish(self, snapshot: BookingSnapshotV2) -> None: ...


@pytest.mark.parametrize(
    "port", [PlaceService, RouteService, QuoteService, BookingService, TripService, HandoffQueue, ConversationSink]
)
def test_a_host_adapter_satisfies_each_port(port: type) -> None:
    assert isinstance(_FakeHost(), port)


def test_an_object_missing_a_method_does_not_satisfy_a_port() -> None:
    class Half:
        async def say(self, text: str) -> None: ...

    assert not isinstance(Half(), ConversationSink)


def test_contract_files_are_utf8_json() -> None:
    for path in Path(CONTRACTS).glob("*.json"):
        json.loads(path.read_text(encoding="utf-8"))
