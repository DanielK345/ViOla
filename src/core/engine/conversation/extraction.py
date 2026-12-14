"""What a customer turn means.

This is the only place a model is allowed to participate, and it is deliberately
narrow: it reads an utterance and reports *what the customer appears to have
said*. It never decides what happens next. Confirmation, the booking guard,
idempotency and every side effect stay deterministic
(``docs/claude-mvp-demo-guide.md`` §7).

Concretely, an :class:`Extraction` carries no coordinate, no candidate id, no
price and no booking reference. There is nowhere for a model to put one.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from src.core.engine.domain import CallSnapshot, Intent, VehicleOption, normalize_query
from src.core.nlu.address_extraction import (
    extract_addresses,
    extract_contextual_correction,
    extract_replacement,
)
from src.core.nlu.affirmation import detect_affirmation
from src.core.nlu.intent import classify_intent
from src.core.nlu.vehicle_match import detect_vehicle

logger = logging.getLogger("alosm.engine")


@dataclass(frozen=True, slots=True)
class Extraction:
    """A reading of one customer turn. Proposals only."""

    intent: Intent
    intent_confidence: float
    pickup_text: str | None = None
    destination_text: str | None = None
    #: True for agreement, False for disagreement, ``None`` for neither. The
    #: third case matters most: a turn that is not an answer must not be read
    #: as one.
    affirmation: bool | None = None
    #: An id from the catalogue the caller supplied, never a free-form label.
    vehicle_id: str | None = None
    #: Which reading produced this, for logs and the session badge.
    source: str = "keyword"


class Extractor(Protocol):
    async def extract(
        self,
        utterance: str,
        snapshot: CallSnapshot,
        vehicles: Sequence[VehicleOption],
    ) -> Extraction: ...


class KeywordExtractor:
    """Deterministic reading. No network, no credential, always available.

    Also the fallback whenever a model is configured but unusable, so a
    provider outage degrades the conversation rather than ending it.
    """

    name = "keyword"

    async def extract(
        self,
        utterance: str,
        snapshot: CallSnapshot,
        vehicles: Sequence[VehicleOption],
    ) -> Extraction:
        guess = classify_intent(utterance)
        addresses = extract_addresses(utterance)
        pickup_text = addresses.pickup
        destination_text = addresses.destination
        contextual = extract_contextual_correction(utterance)
        awaiting = _awaiting(snapshot)
        if contextual and not pickup_text and not destination_text:
            if awaiting == "pickup":
                pickup_text = contextual
            elif awaiting == "destination":
                destination_text = contextual
        replacement = extract_replacement(utterance)
        if replacement and not pickup_text and not destination_text:
            wrong, right = replacement
            # The wrong place names the slot: "không phải Times City mà là Nội
            # Bài" changes the destination without anyone saying "điểm đến".
            slot = _slot_holding(snapshot, wrong) or awaiting
            if slot == "pickup":
                pickup_text = right
            elif slot == "destination":
                destination_text = right
        return Extraction(
            intent=guess.intent,
            intent_confidence=guess.confidence,
            pickup_text=pickup_text,
            destination_text=destination_text,
            # Chỉ ở đúng câu hỏi đọc lại địa chỉ thì «đúng không» mới được
            # tính là đồng ý — xem `_is_tag_question`. `READY_TO_BOOK` cố tình
            # nằm ngoài: cổng chốt đơn phải là một lời đồng ý rõ ràng, không
            # phải một câu hỏi nghe nhầm.
            affirmation=detect_affirmation(utterance, tag_question_confirms=_awaiting(snapshot) is not None),
            vehicle_id=detect_vehicle(utterance, vehicles),
            source=self.name,
        )


class LlmExtractor:
    """Reads the turn with a language model, falling back to keywords.

    The model's output is validated against the same :class:`Extraction` shape
    the keyword reader produces, and a vehicle it names is only accepted if the
    id exists in the catalogue — a hallucinated id is dropped rather than
    carried into the conversation.
    """

    name = "llm"

    def __init__(
        self,
        provider,
        fallback: Extractor | None = None,
        record: Callable[[str, float], None] | None = None,
    ) -> None:
        self._provider = provider
        self._fallback = fallback or KeywordExtractor()
        # Một hàm ghi số, không phải đối tượng đo: gói này không được biết tới
        # tầng API. Đây là lần gọi mạng duy nhất của tầng hội thoại, và cho
        # tới giờ nó nằm trong hộp đen `turn.commit` cùng với geocoder — nhìn
        # con số tổng thì không nói được chậm vì mô hình hay vì tra địa chỉ.
        self._record = record

    def _note(self, started_at: float) -> None:
        if self._record is not None:
            self._record("llm.extract", (time.monotonic() - started_at) * 1000)

    async def extract(
        self,
        utterance: str,
        snapshot: CallSnapshot,
        vehicles: Sequence[VehicleOption],
    ) -> Extraction:
        keyword = await self._fallback.extract(utterance, snapshot, vehicles)
        started_at = time.monotonic()
        try:
            proposal = await self._provider.extract(utterance, _state_for_model(snapshot, vehicles))
        except Exception:
            # An extractor outage must not end a call the deterministic reader
            # can still carry. The utterance itself is customer content and
            # stays out of the log.
            logger.warning("llm.extract.failed", extra={"alosm_fields": {"provider": self._provider.name}})
            # Ghi cả lượt hỏng: một lần timeout tốn đúng bằng ngưỡng timeout,
            # và đó là thời gian khách vẫn phải đợi. Bỏ qua nó thì con số chỉ
            # mô tả những lượt suôn sẻ.
            self._note(started_at)
            return keyword

        self._note(started_at)

        known = {vehicle.id for vehicle in vehicles}
        vehicle_id = proposal.notes.get("vehicle_id") if proposal.notes else None
        if vehicle_id not in known:
            vehicle_id = None

        # Where the model says nothing, the deterministic reading stands. That
        # keeps a terse model from erasing something the keywords did catch.
        return Extraction(
            intent=proposal.intent if proposal.intent is not Intent.UNKNOWN else keyword.intent,
            intent_confidence=(
                proposal.intent_confidence if proposal.intent is not Intent.UNKNOWN else keyword.intent_confidence
            ),
            pickup_text=proposal.pickup_text or keyword.pickup_text,
            destination_text=proposal.destination_text or keyword.destination_text,
            affirmation=(proposal.affirmation if proposal.affirmation is not None else keyword.affirmation),
            vehicle_id=vehicle_id or keyword.vehicle_id,
            source=self.name,
        )


def _state_for_model(snapshot: CallSnapshot, vehicles: Sequence[VehicleOption]) -> dict[str, object]:
    """The minimum context the model needs to read the turn.

    Coordinates are not included: the model has no use for them and no business
    proposing one.
    """
    return {
        "status": snapshot.status.value,
        "intent": snapshot.intent.value,
        "pickup": snapshot.pickup.selected.display_address if snapshot.pickup.selected else None,
        "destination": (snapshot.destination.selected.display_address if snapshot.destination.selected else None),
        "awaiting_confirmation_for": _awaiting(snapshot),
        "vehicles": [{"id": vehicle.id, "label": vehicle.label, "seats": vehicle.seats} for vehicle in vehicles],
    }


def _slot_holding(snapshot: CallSnapshot, spoken: str) -> str | None:
    """Which slot currently holds the place the customer is naming.

    Compared on the words the customer used *and* on the resolved address, since
    "Hồ Gươm" is what they said and "Hồ Hoàn Kiếm, Đinh Tiên Hoàng" is what is
    stored. A name that fits both slots is ambiguous and decides nothing.
    """
    target = normalize_query(spoken)
    if not target:
        return None
    holders = []
    for kind, slot in (("pickup", snapshot.pickup), ("destination", snapshot.destination)):
        texts = [slot.raw or ""]
        if slot.selected is not None:
            texts.append(slot.selected.display_address)
        if any(target in normalize_query(text) or (normalize_query(text) and normalize_query(text) in target) for text in texts):
            holders.append(kind)
    return holders[0] if len(holders) == 1 else None


def _awaiting(snapshot: CallSnapshot) -> str | None:
    from src.core.engine.domain import CallStatus

    if snapshot.status is CallStatus.CONFIRMING_PICKUP:
        return "pickup"
    if snapshot.status is CallStatus.CONFIRMING_DESTINATION:
        return "destination"
    return None
