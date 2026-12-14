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
    "four": 4,
    "nam": 5,
    "5": 5,
    "five": 5,
    "sau": 6,
    "6": 6,
    "six": 6,
    "bay": 7,
    "7": 7,
    "seven": 7,
}


#: The unit that follows a seat count. "chỗ" (also "chỗ ngồi") is the spoken
#: Vietnamese form; "seater"/"seats" is what a customer says when they read the
#: English menu aloud ("4 seater", "7-seater", "four seats"). Diacritics are
#: already gone by the time this runs, and ``normalize_query`` turns the hyphen
#: of "4-seater" into a space.
_SEAT_UNIT = r"(?:cho(?:\s+ngoi)?|seat(?:er|ers|s)?)(?![a-z])"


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
_SEAT_PHRASE = re.compile(r"(?:^|\s)(" + "|".join(sorted(_SEAT_WORDS, key=len, reverse=True)) + r")\s*" + _SEAT_UNIT)


#: Any seat count, including one the catalogue does not have ("xe 16 chỗ",
#: "9 seater"). Used only to tell the customer the car they asked for is not on
#: offer; it never selects a vehicle.
_ANY_SEAT_PHRASE = re.compile(
    r"(?:^|\s)(?P<lead>(?:xe|o to|oto|loai|goi|dat|chon|di)\s+)?(?P<count>\d{1,3})\s*(?P<unit>" + _SEAT_UNIT + r")"
)


#: Names for the cars on the menu that customers say in English, or in the
#: shorthand a dispatcher uses. Each is rewritten to the word that already
#: singles the car out in its label, so one matching path serves both
#: languages and the catalogue stays the only source of truth.
_ALIASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:motorbikes?|motorcycles?|scooters?|bikes?|xe om)\b"), "xe may"),
    (re.compile(r"\b(?:luxury|premium|vip)\b"), "cao cap"),
)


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
    for pattern, replacement in _ALIASES:
        text = pattern.sub(replacement, text)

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


#: Vehicles customers ask for that no ride-hailing menu here carries. The spoken
#: form is what the agent says back, so the customer hears the thing they asked
#: for named — not a generic refusal. "taxi" is deliberately absent: customers
#: say it for "a ride" ("gọi taxi cho tôi", "book a taxi"), and every car on the
#: menu is one.
_UNSUPPORTED_KINDS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:xe|o to|oto)\s+dien\b|\bvinfast\b"), "xe điện"),
    (re.compile(r"\bxe\s+tai\b"), "xe tải"),
    (re.compile(r"\bxe\s+(?:buyt|bus|khach)\b|\bbus\b"), "xe buýt hoặc xe khách"),
    (re.compile(r"\b(?:limousine|limo)\b"), "xe limousine"),
    (re.compile(r"\bxe\s+dap\b"), "xe đạp"),
    (re.compile(r"\bxe\s+(?:ban tai|pickup)\b"), "xe bán tải"),
    (re.compile(r"\bxe\s+(?:cuu thuong)\b"), "xe cứu thương"),
    (re.compile(r"\b(?:minivan|xe van)\b"), "xe van"),
)


def detect_unsupported_vehicle(
    utterance: str,
    vehicles: Sequence[VehicleOption],
    *,
    awaiting_vehicle: bool = False,
) -> str | None:
    """The car the customer asked for, spoken, when the menu does not carry it.

    Two shapes: a seat count nobody offers ("xe 16 chỗ", "9 seater"), and a
    kind of vehicle that is not a taxi-style car at all ("xe điện", "xe tải").
    Returns ``None`` when the turn names a car that *is* offered — that is
    :func:`detect_vehicle`'s job — so a customer who says a supported thing is
    never told it is unavailable.

    "chỗ" with diacritics stripped is "cho", which is also "chợ" — "số 24 chợ
    Đồng Xuân" must not read as a 24-seater. A bare count is therefore believed
    only when the machine is waiting for a car (``awaiting_vehicle``) or the
    count follows a word that asks for one ("xe", "loại", "đặt"…). The English
    "seater" has no such twin and is always believed.
    """
    if detect_vehicle(utterance, vehicles) is not None:
        return None

    text = _HANG_UP_PHRASE.sub(" ", normalize_query(utterance))
    offered = {vehicle.seats for vehicle in vehicles}
    for match in _ANY_SEAT_PHRASE.finditer(text):
        count = int(match.group("count"))
        english = match.group("unit").startswith("seat")
        believed = english or awaiting_vehicle or match.group("lead") is not None
        if believed and count > 0 and count not in offered:
            return f"xe {count} chỗ"

    # "four seater" and friends: spelled-out counts that the catalogue lacks.
    spelled = _SEAT_PHRASE.search(text)
    if spelled is not None and (awaiting_vehicle or "seat" in spelled.group(0)) and _SEAT_WORDS[spelled.group(1)] not in offered:
        return f"xe {_SEAT_WORDS[spelled.group(1)]} chỗ"

    for pattern, spoken in _UNSUPPORTED_KINDS:
        if pattern.search(text):
            return spoken
    return None
