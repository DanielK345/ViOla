"""Port of ``web-v2/src/lib/booking-guard.test.ts``, plus the cases only the
server can be held to.

These assertions encode the product invariant, not an implementation detail:
no ride is created from an address that is ambiguous, uncoordinated, or
unconfirmed (``AGENTS.md``).
"""

from __future__ import annotations

import math

import pytest

from src.core.engine.domain import (
    AddressSlot,
    booking_blockers,
    booking_idempotency_key,
    reject_slot,
)
from tests.test_core.engine.factories import candidate, confirmed_slot


class TestBookingBlockers:
    def test_no_blockers_when_both_slots_are_confirmed(self) -> None:
        assert booking_blockers(confirmed_slot("a"), confirmed_slot("b")) == []

    def test_reports_an_ambiguous_slot_as_needing_a_choice(self) -> None:
        ambiguous = AddressSlot(raw="lê lợi", candidates=[candidate("a"), candidate("b")], selected=None)
        blockers = booking_blockers(ambiguous, confirmed_slot("c"))
        assert blockers == ["Cần chọn đúng điểm đón trong danh sách gợi ý."]

    def test_reports_an_unconfirmed_selection(self) -> None:
        unconfirmed = confirmed_slot().model_copy(update={"confirmed": False})
        assert booking_blockers(confirmed_slot("a"), unconfirmed) == ["Khách chưa xác nhận điểm đến."]

    def test_reports_a_non_finite_coordinate(self) -> None:
        broken = candidate().model_copy(update={"lat": math.nan})
        slot = AddressSlot(raw="x", candidates=[broken], selected=broken, confirmed=True)
        assert booking_blockers(slot, confirmed_slot("b")) == ["Không xác định được toạ độ của điểm đón."]

    def test_reports_every_unmet_precondition_not_just_the_first(self) -> None:
        assert len(booking_blockers(AddressSlot(), AddressSlot())) == 2


class TestIdempotencyKey:
    def test_is_stable_across_retries(self) -> None:
        pickup, destination = confirmed_slot("a"), confirmed_slot("b")
        first = booking_idempotency_key("CA-1", pickup, destination, "sedan4")
        second = booking_idempotency_key("CA-1", pickup, destination, "sedan4")
        assert first == second

    @pytest.mark.parametrize(
        ("call_id", "pickup_id", "destination_id", "vehicle"),
        [
            ("CA-2", "a", "b", "sedan4"),
            ("CA-1", "z", "b", "sedan4"),
            ("CA-1", "a", "z", "sedan4"),
            ("CA-1", "a", "b", "suv7"),
        ],
    )
    def test_changes_when_any_component_changes(
        self, call_id: str, pickup_id: str, destination_id: str, vehicle: str
    ) -> None:
        baseline = booking_idempotency_key("CA-1", confirmed_slot("a"), confirmed_slot("b"), "sedan4")
        variant = booking_idempotency_key(call_id, confirmed_slot(pickup_id), confirmed_slot(destination_id), vehicle)
        assert variant != baseline


class TestRejectSlot:
    def test_clearing_a_confirmation_also_clears_the_selection(self) -> None:
        rejected = reject_slot(confirmed_slot())
        assert rejected.selected is None
        assert rejected.confirmed is False
        # The candidates and the raw utterance survive so the agent can re-ask
        # without making the customer repeat everything.
        assert rejected.raw == "hồ gươm"
        assert len(rejected.candidates) == 1
