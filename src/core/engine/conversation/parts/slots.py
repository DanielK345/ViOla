"""Address slots: lookup, confirmation, rejection and candidate choice."""

from __future__ import annotations

import asyncio
import logging

from src.core.engine.conversation import prompts
from src.core.engine.conversation.contracts import (
    _AWAITING_SLOT,
)
from src.core.engine.conversation.extraction import Extraction
from src.core.engine.conversation.flow import ActionKind, is_same_place, next_action
from src.core.engine.domain import (
    AddressSlot,
    CallStatus,
    EngineError,
    HandoffReason,
    Intent,
    SlotKind,
    TranscriptRole,
    VehicleOption,
    reject_slot,
)
from src.core.engine.domain.tools import (
    SearchAddressInput,
    SearchAddressOutput,
)
from src.core.nlu.address_extraction import address_or_none, detect_change_requests
from src.core.nlu.candidate_choice import choose_among
from src.core.nlu.spoken_address import normalize_spoken_address

logger = logging.getLogger("alosm.engine")


class SlotsMixin:
    """Address slots: lookup, confirmation, rejection and candidate choice."""

    async def _lookup(self, raw: str) -> SearchAddressOutput | EngineError:
        """The slow half of resolving a slot: network only, no state.

        Separated so two addresses can be looked up at once. Applying the
        results stays sequential — running the whole of ``_resolve_slot``
        concurrently would let two coroutines interleave transcript appends and
        snapshot versions, and the customer would see their turn out of order.
        """
        # What the customer said stays in the slot (``AddressSlot.raw``); only the query a
        # geocoder sees is written out: "mười hai xẹt ba" is "12/3" to a map, not to a person.
        query = normalize_spoken_address(raw)
        if query != raw:
            logger.debug("address.normalized changed=true")
        try:
            return await self._tools.search_address(SearchAddressInput(query=query))
        except EngineError as error:
            return error

    async def _apply_lookup(self, slot: SlotKind, raw: str, outcome: SearchAddressOutput | EngineError) -> None:
        if isinstance(outcome, EngineError):
            await self._update(last_error="Dịch vụ tìm địa chỉ không phản hồi.")
            # Reached only when the map provider *and* its fallback are both
            # down (``FallbackGeocoder``), so there is nothing left to retry —
            # but the customer has just read out an address and is owed a
            # reason before the line changes hands.
            await self._say(prompts.ADDRESS_LOOKUP_DOWN)
            await self._escalate(HandoffReason.TOOL_FAILURE)
            return

        candidates = outcome.candidates
        # Exactly one candidate is a selection, not a confirmation: the customer
        # still has to accept the read-back before it can be booked.
        selected = candidates[0] if len(candidates) == 1 else None
        await self._set_slot(slot, AddressSlot(raw=raw, candidates=candidates, selected=selected, confirmed=False))

        if candidates:
            # Found something, so the count of misses starts over — unless the
            # other address is still one that could not be found: "từ xyzabc
            # đến Times City" finds the second and must not forgive the first.
            other = self._snapshot.destination if slot is SlotKind.PICKUP else self._snapshot.pickup
            if not (other.raw and not other.candidates and other.selected is None):
                await self._update(clarification_attempts=0)
            return

        attempts = self._snapshot.clarification_attempts + 1
        await self._update(clarification_attempts=attempts)
        if self._failures_reached(attempts):
            await self._say(prompts.address_not_found(raw))
            await self._offer_handoff(HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED)
            return
        await self._say(prompts.address_not_found(raw))

    async def _answer_confirmation(self, reading: Extraction) -> bool:
        """Applies a yes/no to the slot currently being read back.

        Returns True when the turn was consumed as an answer. A turn that says
        neither yes nor no falls through to normal handling — the customer may
        be correcting the address instead of answering.
        """
        awaiting = _AWAITING_SLOT.get(self._snapshot.status)
        if awaiting is None or reading.affirmation is None:
            return False

        # A correction carries its own address; treat it as a correction rather
        # than a bare "no", so the customer does not have to say it twice.
        if reading.affirmation is False and (reading.pickup_text or reading.destination_text):
            return False

        if reading.affirmation:
            await self._confirm_slot(awaiting)
        else:
            await self._reject_slot(awaiting)
        return True

    async def _answer_disambiguation(self, utterance: str, reading: Extraction) -> bool:
        """A spoken pick among the addresses just read out.

        "Tòa B", "cái thứ hai", "không phải cái đầu" all select; "không phải
        cái nào" empties the slot and asks for something more specific. Anything
        the chooser cannot read with certainty is *not* consumed, so the
        ordinary path re-reads the options — and counts it, because a pickup is
        booking-critical and a guess is worse than asking again.

        A turn that names a new place ("từ …", "đến …") is a correction, not an
        answer, and goes on to the slot-filling path untouched.
        """
        action = next_action(self._snapshot)
        if action.kind is not ActionKind.DISAMBIGUATE or action.slot is None:
            return False
        if reading.pickup_text or reading.destination_text:
            return False

        slot = action.slot
        current = self._slot(slot)
        choice = choose_among(utterance, [c.display_address for c in current.candidates])

        if choice.index is not None:
            selected = current.candidates[choice.index]
            await self._set_slot(slot, current.model_copy(update={"selected": selected, "confirmed": False}))
            # A resolved question is progress; the next ambiguity starts clean.
            await self._update(clarification_attempts=0)
            if await self._reject_same_place([slot]):
                return True
            await self._prompt_next()
            return True

        if choice.none_of_them:
            await self._set_slot(slot, AddressSlot())
            await self._update(
                status=CallStatus.COLLECTING_PICKUP if slot is SlotKind.PICKUP else CallStatus.COLLECTING_DESTINATION
            )
            await self._say(
                prompts.ASK_MORE_SPECIFIC_PICKUP if slot is SlotKind.PICKUP else prompts.ASK_MORE_SPECIFIC_DESTINATION
            )
            return True

        # Neither a pick nor a refusal. Not guessed at — a pickup is
        # booking-critical — but not ignored either: this is the failure that
        # counts, and the options are read again.
        attempts = self._snapshot.clarification_attempts + 1
        await self._update(clarification_attempts=attempts)
        if self._failures_reached(attempts):
            await self._offer_handoff(HandoffReason.ADDRESS_DISAMBIGUATION_EXHAUSTED)
            return True
        await self._say(prompts.disambiguate([c.display_address for c in current.candidates], retry=True))
        return True

    async def _ensure_intent(self, reading: Extraction) -> bool:
        """Returns False when the turn was escalated instead of classified."""
        if self._snapshot.intent is not Intent.UNKNOWN:
            return True

        if (
            reading.intent is Intent.UNKNOWN or reading.intent_confidence < self._config.intent_confidence_threshold
        ) and not (reading.pickup_text or reading.destination_text):
            # Ask again before suggesting a person. Every uncertainty in this
            # machine gets the same `handoff_offer_after_failures` tries — a
            # low recognition score, an ambiguous address, an unclear intent.
            # An unclear intent once had none: a customer opening with "xin
            # chào" was handed to an operator before AloSM had asked them
            # anything.
            attempts = self._snapshot.intent_attempts + 1
            await self._update(intent_confidence=reading.intent_confidence, intent_attempts=attempts)
            if self._failures_reached(attempts):
                await self._offer_handoff(HandoffReason.LOW_INTENT_CONFIDENCE)
                return False
            await self._say(prompts.ask_intent(attempts - 1))
            return False

        resolved = Intent.BOOK_RIDE if reading.intent is Intent.UNKNOWN else reading.intent
        await self._update(intent=resolved, intent_confidence=reading.intent_confidence)
        return True

    @staticmethod
    def _slot_awaits_address(slot: AddressSlot) -> bool:
        """True when the next bare place the customer says belongs in this slot.

        An empty slot, and one whose lookup found nothing. The second used to
        be skipped because it already held the failed text: after "Em chưa tìm
        được địa chỉ…" the customer answered "Hồ Gươm" and was asked the same
        question again, until the turn ceiling handed the call to an operator.
        A slot with candidates is a disambiguation, not a retry, and is left to
        the choice flow.
        """
        return not slot.raw or (slot.selected is None and not slot.candidates)

    def _pending_lookups(self, utterance: str, reading: Extraction) -> list[tuple[SlotKind, str]]:
        """Which addresses this turn asks us to look up, in the order they apply."""
        wanted: list[tuple[SlotKind, str]] = []
        if reading.pickup_text:
            wanted.append((SlotKind.PICKUP, reading.pickup_text))
        elif (
            self._slot_awaits_address(self._snapshot.pickup)
            and self._snapshot.status is CallStatus.COLLECTING_PICKUP
            and (whole := address_or_none(utterance))
        ):
            # Only when the turn names somewhere. Sending the whole utterance
            # unchecked meant "Ờ, tôi muốn đi từ." went to the geocoder, which
            # answers a preposition with whatever it can find.
            wanted.append((SlotKind.PICKUP, whole))

        if reading.destination_text:
            wanted.append((SlotKind.DESTINATION, reading.destination_text))
        elif (
            self._slot_awaits_address(self._snapshot.destination)
            and self._snapshot.status is CallStatus.COLLECTING_DESTINATION
            and (whole := address_or_none(utterance))
        ):
            wanted.append((SlotKind.DESTINATION, whole))
        return wanted

    async def _fill_slots(self, utterance: str, reading: Extraction) -> bool:
        """Resolve whatever addresses this turn named.

        Returns True when it already asked the customer what to do next (a
        pickup and destination that turned out to be one place), so the caller
        must not ask a second question on top of it.

        Both lookups leave together. They used to run one after the other, and
        a measured call spent 6566 ms in the pair — the geocoder answers in
        about three seconds and we were paying for it twice in series. Applying
        the answers stays sequential and in order, because that is what touches
        the snapshot and the transcript.
        """
        wanted = self._pending_lookups(utterance, reading)
        if not wanted:
            return False

        # Published before the lookups so the screen shows what was heard while
        # the geocoder is still working.
        for slot, raw in wanted:
            await self._set_slot(slot, AddressSlot(raw=raw))

        outcomes = await self._say_if_slow(asyncio.gather(*(self._lookup(raw) for _, raw in wanted)))

        for (slot, raw), outcome in zip(wanted, outcomes, strict=True):
            await self._apply_lookup(slot, raw, outcome)
            # A failed pickup hands the call over; the destination that came
            # with it is no longer ours to answer.
            if self._handed_off:
                return False

        # An operator was just suggested: that is the question on the table, and
        # asking for the address again on top of it would be two at once.
        if self._snapshot.handoff_offer is not None:
            return True

        return await self._reject_same_place([slot for slot, _ in wanted])

    async def _ask_replacement(self, utterance: str, reading: Extraction, vehicles: list[VehicleOption]) -> bool:
        """"Đổi điểm đón" with no new place: ask for it, don't repeat the old offer.

        Before this, the turn named nothing the extractor could use, so the
        machine fell through to re-reading the quote — and the customer who had
        just said they wanted something different heard the same thing again.
        Only the slots asked about are cleared, so everything else they agreed to
        stays agreed. A turn that carries the new value is not handled here.
        """
        if self._snapshot.intent is Intent.UNKNOWN or reading.pickup_text or reading.destination_text:
            return False
        requested = detect_change_requests(utterance)
        if not requested:
            return False

        if "vehicle" in requested and reading.vehicle_id:
            # "đổi điểm đến và đổi xe sang 7 chỗ": the car is named, so apply it
            # and carry on asking about the place.
            await self._update(vehicle_id=reading.vehicle_id)
            requested.remove("vehicle")
        if not requested:
            return False

        places = [kind for kind in requested if kind != "vehicle"]
        if not places:
            offered = [vehicle.label[:1].lower() + vehicle.label[1:] for vehicle in vehicles]
            await self._say(prompts.ask_new_vehicle(offered))
            return True

        slots = [SlotKind.PICKUP if kind == "pickup" else SlotKind.DESTINATION for kind in places]
        for slot in slots:
            await self._set_slot(slot, AddressSlot())
        await self._update(
            status=CallStatus.COLLECTING_PICKUP if slots[0] is SlotKind.PICKUP else CallStatus.COLLECTING_DESTINATION,
            clarification_attempts=0,
        )
        labels = ["điểm đón" if slot is SlotKind.PICKUP else "điểm đến" for slot in slots]
        await self._say(prompts.ask_new_places(labels))
        return True

    async def _reject_same_place(self, changed: list[SlotKind]) -> bool:
        """Refuse a trip that starts and ends in the same place.

        Runs once the turn's lookups are applied, so a swap ("đón ở B, đến A")
        is judged on its result and not halfway. The slot the customer *just*
        named is the one dropped — the other was already agreed — and when one
        turn named both, the destination goes, because it was spoken last.
        Returns True when it spoke, so the caller does not ask a second question.
        """
        pickup, destination = self._snapshot.pickup.selected, self._snapshot.destination.selected
        if not is_same_place(pickup, destination) or not changed:
            return False

        redo = SlotKind.PICKUP if changed == [SlotKind.PICKUP] else SlotKind.DESTINATION
        # A single-candidate lookup is the only way both can be "selected" here;
        # a still-ambiguous slot has no selection to compare.
        await self._set_slot(redo, AddressSlot())
        await self._update(
            status=CallStatus.COLLECTING_PICKUP if redo is SlotKind.PICKUP else CallStatus.COLLECTING_DESTINATION,
            clarification_attempts=0,
        )
        spoken = (pickup or destination).display_address  # type: ignore[union-attr]
        await self._say(prompts.same_place(spoken, redo="điểm đón" if redo is SlotKind.PICKUP else "điểm đến"))
        return True

    async def choose_candidate(self, slot: SlotKind, candidate_id: str) -> bool:
        async with self._lock:
            if not self._accepting_commands:
                return False
            current = self._slot(slot)
            selected = next((c for c in current.candidates if c.id == candidate_id), None)
            if selected is None:
                # The candidate list moved on; re-asking beats booking the wrong place.
                return False
            await self._set_slot(slot, current.model_copy(update={"selected": selected, "confirmed": False}))
            await self._append(TranscriptRole.CUSTOMER, prompts.chose_candidate(selected.display_address))
            if await self._reject_same_place([slot]):
                return True
            await self._prompt_next()
            return True

    async def confirm_slot(self, slot: SlotKind) -> bool:
        """The only place ``confirmed`` becomes true."""
        async with self._lock:
            if not self._accepting_commands:
                return False
            return await self._confirm_slot(slot)

    async def _confirm_slot(self, slot: SlotKind, *, echo: bool = True) -> bool:
        current = self._slot(slot)
        if current.selected is None:
            # Nothing has been read back yet, so there is nothing the customer
            # could have agreed to.
            return False
        await self._set_slot(slot, current.model_copy(update={"confirmed": True}))
        if echo:
            await self._append(TranscriptRole.CUSTOMER, prompts.CONFIRMED_SHORT)
        await self._prompt_next()
        return True

    async def reject_slot(self, slot: SlotKind) -> bool:
        """Rejection clears the selection and the confirmation, then re-asks."""
        async with self._lock:
            if not self._accepting_commands:
                return False
            return await self._reject_slot(slot)

    async def _reject_slot(self, slot: SlotKind, *, echo: bool = True) -> bool:
        cleared = reject_slot(self._slot(slot))
        await self._set_slot(slot, cleared.model_copy(update={"raw": None, "candidates": []}))
        if echo:
            await self._append(TranscriptRole.CUSTOMER, prompts.REJECTED_SHORT)
        await self._prompt_next()
        return True
