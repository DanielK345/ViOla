"""Matches a spoken vehicle choice to the offered options."""

from __future__ import annotations

import re
from collections.abc import Sequence

from src.core.engine.domain import (
    VehicleOption,
    normalize_query,
)

#: Seat counts as people say them. Every one of these words means something
#: else on its own — "năm" is "year", "sáu" is a name — so a bare number is
#: never enough: "chỗ" has to follow.
#:
#: "tư" is deliberately absent. It strips to the same "tu" as "từ", so
#: "đón tôi từ chỗ cũ" would book a four-seater nobody asked for. Nothing is
#: lost: the spoken forms are "bốn chỗ" and "4 chỗ", not "tư chỗ".
_SEAT_WORDS = {
    "bon": 4,
    "4": 4,
    "nam": 5,
    "5": 5,
    "sau": 6,
    "6": 6,
    "bay": 7,
    "7": 7,
}


#: A seat count as spoken: the number word, then "chỗ" (diacritics stripped by
#: ``normalize_query``), then anything that is not another letter.
#:
#: The trailing ``(?![a-z])`` is the fix for a reported miss: STT ends a short
#: answer with punctuation, so "4 chỗ." tokenized as ``["4", "cho."]`` and an
#: equality check against "cho" failed — the customer answered and was asked
#: again. ``normalize_query`` now drops punctuation upstream (still mirroring the
#: web client's ``normalizeQuery``, which must not drift), so this boundary is
#: belt-and-braces rather than the only guard. ``\s*`` covers "4chỗ" from the
#: same source, and the leading boundary keeps the "2" in "xe 12 chỗ" from
#: reading as a seat count.
_SEAT_PHRASE = re.compile(r"(?:^|\s)(" + "|".join(sorted(_SEAT_WORDS, key=len, reverse=True)) + r")\s*cho(?![a-z])")


#: Label words shared by every car in the catalogue, so they name none of them.
_GENERIC_LABEL_WORDS = frozenset({"xe", "cho"})


def _distinctive_label_words(label: str) -> frozenset[str]:
    """The words of a label that actually single out *this* car.

    Digits are excluded on purpose: "4" turns up in half the addresses in Hà
    Nội, and matching on it would read "số 4 Trần Hưng Đạo" as a car choice.
    A label with nothing distinctive left ("Xe 4 chỗ") is matched by seat count
    instead.
    """
    return frozenset(
        word for word in normalize_query(label).split() if word.isalpha() and word not in _GENERIC_LABEL_WORDS
    )


#: "cúp máy" / "gác máy" hang up the call; the "máy" in them must not read as "xe máy".
_HANG_UP_PHRASE = re.compile(r"\b(?:cup|gac|tat|bam)\s+may\b")


def _names(word: str, text: str) -> bool:
    """Whether ``text`` contains ``word`` whole, not as part of a longer one."""
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def detect_vehicle(utterance: str, vehicles: Sequence[VehicleOption]) -> str | None:
    """Which vehicle the customer named, if any.

    Three readings, most specific first. The words that single out one car come
    before the full label, so "xe 4 chỗ tiết kiệm" reaches the economy car
    instead of stopping at the sedan whose whole label it happens to contain.
    Seat count comes last because several cars can share one.
    """
    text = _HANG_UP_PHRASE.sub(" ", normalize_query(utterance))

    for vehicle in vehicles:
        distinctive = _distinctive_label_words(vehicle.label)
        if distinctive and all(_names(word, text) for word in distinctive):
            return vehicle.id

    for vehicle in vehicles:
        if normalize_query(vehicle.label) in text:
            return vehicle.id

    seat_match = _SEAT_PHRASE.search(text)
    if seat_match is None:
        return None
    return _plainest_with_seats(_SEAT_WORDS[seat_match.group(1)], vehicles)


def _plainest_with_seats(seats: int, vehicles: Sequence[VehicleOption]) -> str | None:
    """The standard car with that many seats — "4 chỗ" is the sedan, not the eco.

    Several cars share a seat count, so a bare "4 chỗ" has to resolve to one of
    them. It resolves to the one with nothing distinctive in its name, because
    that is the plain car the customer asked for; the economy variant is reached
    by naming it ("xe tiết kiệm"). Left implicit this was catalogue order, which
    made a reordered catalogue change what a customer gets.
    """
    matching = [v for v in vehicles if v.seats == seats]
    if not matching:
        return None
    plain = next((v for v in matching if not _distinctive_label_words(v.label)), None)
    return (plain or matching[0]).id
