"""The booking draft: slots, quote, confirmation and invalidation rules."""

from __future__ import annotations

import hashlib
import time

from pydantic import BaseModel, ConfigDict, Field

from src.core.domain.places import PlaceCandidate
from src.core.domain.quote import BookingResult, QuoteSnapshot
from src.core.domain.types import BookingField, BookingSlotStatus, BookingTarget, ConfirmationStatus, VehicleType
from src.core.domain.vehicle import (
    _VEHICLE_OPTION_DETAILS,
    _VEHICLE_SPOKEN_LABELS,
    VEHICLE_TYPE_ORDER,
    vehicle_spoken_label,
)
from src.core.nlu.place_query import is_valid_place_query


class BookingDraft(BaseModel):
    """Mutable draft with deterministic dependent-field invalidation."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    pickup_query: str | None = None
    pickup: PlaceCandidate | None = None
    pickup_candidates: list[PlaceCandidate] = Field(default_factory=list)
    destination_query: str | None = None
    destination: PlaceCandidate | None = None
    destination_candidates: list[PlaceCandidate] = Field(default_factory=list)
    pending_candidate_target: BookingTarget | None = None
    last_selected_candidate_target: BookingTarget | None = None
    last_selected_candidate_at: float | None = None
    pending_reselection_target: BookingTarget | None = None
    pending_reselection_place_id: str | None = None
    vehicle_query: str | None = None
    vehicle_type: VehicleType | None = None
    quote: QuoteSnapshot | None = None
    confirmation_status: ConfirmationStatus = "not_requested"
    confirmation_fingerprint: str | None = None
    cancellation_confirmation_booking_id: str | None = None
    booking: BookingResult | None = None
    revision: int = 0

    def _invalidate_quote_and_confirmation(self) -> None:
        self.quote = None
        self.confirmation_status = "not_requested"
        self.confirmation_fingerprint = None
        self.cancellation_confirmation_booking_id = None
        self.booking = None

    def _next_pending_candidate_target(self) -> BookingTarget | None:
        # A later candidate list must never skip an earlier unresolved slot.
        # Returning None when the first unresolved place has no candidates
        # makes the workflow ask for that value before accepting ordinals for a
        # destination list that may already have been prepared by a barge-in.
        if self.pickup is None:
            return "pickup" if self.pickup_candidates else None
        if self.destination is None:
            return "destination" if self.destination_candidates else None
        return None

    def _clear_pending_reselection(self) -> None:
        self.pending_reselection_target = None
        self.pending_reselection_place_id = None

    def set_candidates(
        self,
        target: BookingTarget,
        query: str,
        candidates: list[PlaceCandidate],
    ) -> None:
        if not is_valid_place_query(query):
            raise ValueError("PLACE_QUERY_INVALID")
        if target == "pickup":
            self.pickup_query = query
            self.pickup = None
            self.pickup_candidates = candidates
        else:
            self.destination_query = query
            self.destination = None
            self.destination_candidates = candidates
        self.pending_candidate_target = self._next_pending_candidate_target()
        self._invalidate_quote_and_confirmation()
        self._clear_pending_reselection()
        self.revision += 1

    def select_place(self, target: BookingTarget, place_id: str) -> PlaceCandidate:
        candidates = self.pickup_candidates if target == "pickup" else self.destination_candidates
        selected = next((candidate for candidate in candidates if candidate.place_id == place_id), None)
        if selected is None:
            raise ValueError("PLACE_CANDIDATE_NOT_IN_CURRENT_SEARCH")
        current = self.pickup if target == "pickup" else self.destination
        if current != selected:
            if target == "pickup":
                self.pickup = selected
            else:
                self.destination = selected
            self._invalidate_quote_and_confirmation()
            self.revision += 1
            self.last_selected_candidate_target = target
            self.last_selected_candidate_at = time.time()
            self._clear_pending_reselection()
        self.pending_candidate_target = self._next_pending_candidate_target()
        return selected

    def stage_candidate_reselection(self, target: BookingTarget, place_id: str) -> PlaceCandidate:
        """Hold one uncertain ordinal correction until the user confirms it."""

        candidates = self.pickup_candidates if target == "pickup" else self.destination_candidates
        selected = next((candidate for candidate in candidates if candidate.place_id == place_id), None)
        if selected is None:
            raise ValueError("PLACE_CANDIDATE_NOT_IN_CURRENT_SEARCH")
        self.pending_reselection_target = target
        self.pending_reselection_place_id = place_id
        self._invalidate_quote_and_confirmation()
        self.revision += 1
        return selected

    def confirm_candidate_reselection(self) -> tuple[BookingTarget, PlaceCandidate]:
        """Commit the candidate previously staged by an uncertain ordinal."""

        target = self.pending_reselection_target
        place_id = self.pending_reselection_place_id
        if target is None or place_id is None:
            raise ValueError("PLACE_RESELECTION_NOT_PENDING")
        return target, self.select_place(target, place_id)

    def reopen_candidate_selection(self, target: BookingTarget) -> None:
        """Return one selected place to clarification after an explicit mistake cue."""

        candidates = self.pickup_candidates if target == "pickup" else self.destination_candidates
        if not candidates:
            raise ValueError("PLACE_CANDIDATES_REQUIRED")
        if target == "pickup":
            self.pickup = None
        else:
            self.destination = None
        self.last_selected_candidate_target = target
        self.last_selected_candidate_at = time.time()
        self._clear_pending_reselection()
        self.pending_candidate_target = self._next_pending_candidate_target()
        self._invalidate_quote_and_confirmation()
        self.revision += 1

    def place_clarification(self, target: BookingTarget) -> dict[str, object] | None:
        """Return one target-owned candidate list without coupling it to the other slot."""

        candidates = self.pickup_candidates if target == "pickup" else self.destination_candidates
        selected = self.pickup if target == "pickup" else self.destination
        query = self.pickup_query if target == "pickup" else self.destination_query
        if not candidates:
            return None
        selected_index = next(
            (
                index
                for index, candidate in enumerate(candidates, start=1)
                if selected is not None and candidate.place_id == selected.place_id
            ),
            None,
        )
        fingerprint = hashlib.sha256("|".join(candidate.place_id for candidate in candidates).encode()).hexdigest()[:10]
        return {
            "clarification_id": f"{target}:{fingerprint}",
            "target": target,
            "query": query,
            "selected_index": selected_index,
            "options": [
                {
                    "index": index,
                    "display_name": candidate.display_name,
                    "subtitle": candidate.address,
                }
                for index, candidate in enumerate(candidates, start=1)
            ],
        }

    def pending_place_clarification(self) -> dict[str, object] | None:
        """Compatibility projection for clients that only understand one active list."""

        # Derive this projection instead of trusting persisted pointers from an
        # older worker version that allowed the most recently changed field to
        # jump the booking order.
        target = self._next_pending_candidate_target()
        return self.place_clarification(target) if target is not None else None

    def booking_clarifications(self) -> dict[str, object | None]:
        """Publish independent pickup, destination and vehicle choice objects."""

        vehicle_options: dict[str, object] | None = None
        if self.vehicle_type is None:
            vehicle_options = {
                "clarification_id": "vehicle_type:catalog-v1",
                "target": "vehicle_type",
                "query": self.vehicle_query,
                "selected_index": None,
                "options": [
                    {
                        "index": index,
                        "value": vehicle_type,
                        "display_name": _VEHICLE_SPOKEN_LABELS[vehicle_type].capitalize(),
                        "subtitle": _VEHICLE_OPTION_DETAILS[vehicle_type],
                    }
                    for index, vehicle_type in enumerate(VEHICLE_TYPE_ORDER, start=1)
                ],
            }
        return {
            "pickup": self.place_clarification("pickup"),
            "destination": self.place_clarification("destination"),
            "vehicle_type": vehicle_options,
        }

    def set_vehicle_type(self, vehicle_type: VehicleType) -> None:
        if self.vehicle_type != vehicle_type or self.vehicle_query is not None:
            self.vehicle_type = vehicle_type
            self.vehicle_query = None
            self.pending_candidate_target = self._next_pending_candidate_target()
            self._invalidate_quote_and_confirmation()
            self.revision += 1

    def mark_vehicle_needs_clarification(self, query: str) -> None:
        """Record a vehicle phrase that cannot yet map to one supported class."""

        normalized_query = " ".join(query.split())[:200]
        if not normalized_query:
            raise ValueError("VEHICLE_QUERY_REQUIRED")
        self.vehicle_query = normalized_query
        self.vehicle_type = None
        # A vehicle change cannot take ordinal ownership while pickup or
        # destination still needs clarification.
        self.pending_candidate_target = self._next_pending_candidate_target()
        self._invalidate_quote_and_confirmation()
        self.revision += 1

    def slot_status(self, field: BookingField) -> BookingSlotStatus:
        """Return the authoritative workflow/UI status for a required slot."""

        if field == "pickup":
            if self.pickup is not None:
                return "resolved"
            if self.pickup_query or self.pickup_candidates:
                return "needs_clarification"
            return "missing"
        if field == "destination":
            if self.destination is not None:
                return "resolved"
            if self.destination_query or self.destination_candidates:
                return "needs_clarification"
            return "missing"
        if self.vehicle_type is not None:
            return "resolved"
        if self.vehicle_query:
            return "needs_clarification"
        return "missing"

    def slot_statuses(self) -> dict[BookingField, BookingSlotStatus]:
        return {field: self.slot_status(field) for field in ("pickup", "destination", "vehicle_type")}

    def slot_labels(self) -> dict[BookingField, str | None]:
        """Expose the verified value or the user's unresolved phrase for each slot."""

        return {
            "pickup": self.pickup.display_name if self.pickup is not None else self.pickup_query,
            "destination": (self.destination.display_name if self.destination is not None else self.destination_query),
            "vehicle_type": vehicle_spoken_label(self.vehicle_type) or self.vehicle_query,
        }

    def next_required_field(self) -> BookingField | None:
        return next(
            (field for field in ("pickup", "destination", "vehicle_type") if self.slot_status(field) != "resolved"),
            None,
        )

    def all_required_slots_resolved(self) -> bool:
        return self.next_required_field() is None

    def set_quote(self, quote: QuoteSnapshot) -> None:
        if self.pickup is None or self.destination is None or self.vehicle_type is None:
            raise ValueError("BOOKING_CONTEXT_INCOMPLETE")
        expected = (self.pickup.place_id, self.destination.place_id, self.vehicle_type)
        actual = (quote.pickup_place_id, quote.destination_place_id, quote.vehicle_type)
        if actual != expected:
            raise ValueError("QUOTE_CONTEXT_MISMATCH")
        self.quote = quote
        self.confirmation_status = "not_requested"
        self.confirmation_fingerprint = None
        self.cancellation_confirmation_booking_id = None
        self.booking = None
        self.revision += 1

    def request_confirmation(self) -> None:
        if self.quote is None:
            raise ValueError("QUOTE_REQUIRED_BEFORE_CONFIRMATION")
        self.confirmation_status = "awaiting"
        self.confirmation_fingerprint = self.quote.fingerprint
        self.revision += 1

    def confirm(self) -> None:
        if self.quote is None or self.confirmation_status != "awaiting":
            raise ValueError("BOOKING_NOT_AWAITING_CONFIRMATION")
        if self.confirmation_fingerprint != self.quote.fingerprint:
            raise ValueError("BOOKING_CONTEXT_CHANGED")
        self.confirmation_status = "confirmed"
        self.revision += 1

    def quote_or_raise(self) -> QuoteSnapshot:
        if self.quote is None:
            raise ValueError("QUOTE_REQUIRED")
        return self.quote

    def require_creatable(self) -> QuoteSnapshot:
        quote = self.quote_or_raise()
        if self.confirmation_status != "confirmed":
            raise ValueError("EXPLICIT_CONFIRMATION_REQUIRED")
        if self.confirmation_fingerprint != quote.fingerprint:
            raise ValueError("BOOKING_CONTEXT_CHANGED")
        return quote

    def set_booking(self, booking: BookingResult) -> None:
        self.require_creatable()
        if self.booking is not None and self.booking.booking_id != booking.booking_id:
            raise ValueError("BOOKING_ALREADY_CREATED")
        self.booking = booking
        self.cancellation_confirmation_booking_id = None
        self.revision += 1

    def mark_booking_cancelled(self, booking: BookingResult) -> None:
        if self.booking is None or self.booking.booking_id != booking.booking_id:
            raise ValueError("BOOKING_NOT_FOUND_IN_DRAFT")
        if booking.status != "CANCELLED":
            raise ValueError("BOOKING_CANCEL_NOT_CONFIRMED")
        self.booking = booking
        self.cancellation_confirmation_booking_id = None
        self.revision += 1

    def request_cancellation_confirmation(self) -> None:
        if self.booking is None:
            raise ValueError("BOOKING_REQUIRED_BEFORE_CANCELLATION_CONFIRMATION")
        self.cancellation_confirmation_booking_id = self.booking.booking_id
        self.revision += 1

    def clear_cancellation_confirmation(self) -> None:
        if self.cancellation_confirmation_booking_id is not None:
            self.cancellation_confirmation_booking_id = None
            self.revision += 1

    def public_state(self) -> dict[str, object]:
        return {
            "schema_version": "1",
            "revision": self.revision,
            "pickup": self.pickup.model_dump() if self.pickup else None,
            "destination": self.destination.model_dump() if self.destination else None,
            "vehicle_type": self.vehicle_type,
            "quote": self.quote.model_dump() if self.quote else None,
            "confirmation_status": self.confirmation_status,
            "cancellation_confirmation_pending": self.cancellation_confirmation_booking_id is not None,
            "booking": self.booking.model_dump() if self.booking else None,
            "slot_statuses": self.slot_statuses(),
            "slot_labels": self.slot_labels(),
            "next_required_field": self.next_required_field(),
            "all_required_slots_resolved": self.all_required_slots_resolved(),
            "pending_place_clarification": self.pending_place_clarification(),
            "clarifications": self.booking_clarifications(),
        }

    def conversation_summary(self) -> str:
        """Return the minimum booking context needed by the conversational agent."""

        details: list[str] = []
        if self.pickup is not None:
            details.append(f"điểm đón {self.pickup.display_name}")
        elif self.pickup_query:
            details.append(f"điểm đón chưa xác nhận từ lời nói {self.pickup_query}")
        if self.destination is not None:
            details.append(f"điểm đến {self.destination.display_name}")
        elif self.destination_query:
            details.append(f"điểm đến chưa xác nhận từ lời nói {self.destination_query}")
        vehicle_label = vehicle_spoken_label(self.vehicle_type)
        if vehicle_label:
            details.append(f"loại xe {vehicle_label}")
        if self.booking is not None:
            if self.booking.status == "CANCELLED":
                details.append(f"chuyến mã {self.booking.booking_id} đã hủy")
            else:
                details.append(f"đã tạo chuyến mã {self.booking.booking_id}")
        elif self.confirmation_status == "confirmed":
            details.append("khách đã xác nhận và đang chờ tạo chuyến")
        elif self.confirmation_status == "awaiting":
            details.append("đang chờ khách xác nhận đặt chuyến")
        elif self.quote is not None:
            details.append("đã có báo giá nhưng chưa yêu cầu xác nhận")

        return "; ".join(details) if details else "chưa có thông tin đặt xe"
