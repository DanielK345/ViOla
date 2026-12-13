"""The engine's CallSnapshot publishes as snapshot v2."""

from __future__ import annotations

from src.core.domain.snapshot import BookingSnapshotV2
from src.core.engine.conversation import ConversationConfig, ConversationMachine
from src.core.engine.domain import CallSnapshot, CallStatus, HandoffReason, SlotKind
from src.core.engine.snapshot_bridge import quote_fingerprint, snapshot_from_call
from tests.test_core.engine.support import FakeQueue, FakeTools, build_providers
from tests.test_core.engine.test_machine import CUSTOMER, FIXED_NOW_MS, RecordingSink


async def _machine() -> tuple[ConversationMachine, RecordingSink]:
    sink = RecordingSink()
    machine = ConversationMachine(
        call_id="CA-BRIDGE",
        actor=CUSTOMER,
        tools=FakeTools(build_providers(), FakeQueue()),
        sink=sink,
        config=ConversationConfig(),
        started_at=1_770_000_000_000,
        now_ms=lambda: FIXED_NOW_MS,
    )
    await machine.start()
    return machine, sink


def _publish(call: CallSnapshot) -> BookingSnapshotV2:
    snapshot = snapshot_from_call(call, session_id="s-1")
    assert BookingSnapshotV2.model_validate_json(snapshot.model_dump_json()) == snapshot
    return snapshot


async def test_a_fresh_call_is_collecting_with_pickup_next() -> None:
    machine, _ = await _machine()
    snapshot = _publish(machine.snapshot)
    assert snapshot.status == "COLLECTING"
    assert snapshot.next_required_field == "pickup"
    assert snapshot.revision == machine.snapshot.version
    assert [option.value for option in snapshot.vehicle.options] == ["MOTORBIKE", "CAR_4", "CAR_7", "LUXURY"]


async def test_selected_addresses_keep_their_coordinates_and_are_not_confirmed_yet() -> None:
    machine, _ = await _machine()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    snapshot = _publish(machine.snapshot)

    assert snapshot.intent == "BOOK_RIDE"
    assert snapshot.pickup.selected is not None and snapshot.pickup.confirmed is False
    assert snapshot.pickup.selected.lat is not None and snapshot.pickup.selected.lng is not None
    assert snapshot.dropoff.selected is not None
    assert snapshot.pickup.raw


async def test_confirming_a_slot_flips_confirmed() -> None:
    machine, _ = await _machine()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await machine.confirm_slot(SlotKind.PICKUP)
    snapshot = _publish(machine.snapshot)
    assert snapshot.pickup.confirmed is True and snapshot.dropoff.confirmed is False


async def test_a_handoff_publishes_its_reason() -> None:
    machine, _ = await _machine()
    await machine.escalate(HandoffReason.CUSTOMER_REQUESTED)
    snapshot = _publish(machine.snapshot)
    assert machine.snapshot.status is CallStatus.HANDOFF_PENDING
    assert snapshot.status == "HANDOFF"
    assert snapshot.handoff is not None
    assert snapshot.handoff.status == "pending"
    assert snapshot.handoff.reason_code == HandoffReason.CUSTOMER_REQUESTED.value


async def test_the_quote_fingerprint_changes_with_the_amount() -> None:
    machine, _ = await _machine()
    await machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await machine.confirm_slot(SlotKind.PICKUP)
    await machine.confirm_slot(SlotKind.DESTINATION)
    await machine.submit_utterance("xe 4 chỗ")
    await machine.submit_utterance("đi luôn")
    call = machine.snapshot
    assert call.fare is not None
    snapshot = _publish(call)
    assert snapshot.quote is not None
    assert snapshot.quote.amount == call.fare.amount
    assert snapshot.quote.fingerprint == quote_fingerprint(call, call.fare)
    cheaper = call.fare.model_copy(update={"amount": call.fare.amount - 1000})
    assert quote_fingerprint(call, cheaper) != snapshot.quote.fingerprint
