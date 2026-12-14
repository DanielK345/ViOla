"""Reads pickup and destination out of a Vietnamese utterance."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ExtractedAddresses:
    pickup: str | None
    destination: str | None


_BOTH = re.compile(r"\btừ\s+(.+?)\s+(?:đến|về|tới)\s+(.+)$", re.IGNORECASE)


#: "đi từ X" is where the customer starts, not where they are going. Without
#: the lookahead, ``đi`` matched first and the whole of "từ Hồ Gươm" became the
#: destination — the trip pointed backwards and the preposition came with it.
_DESTINATION_ONLY = re.compile(r"\b(?:đến|về|tới|đi)\s+(?!từ\b)(.+)$", re.IGNORECASE)


_PICKUP_ONLY = re.compile(r"\btừ\s+(.+)$", re.IGNORECASE)


#: "Đón tôi ở A, đi B" — the other way a route arrives, and the one a customer
#: reaches for when they name where they are standing first.
#:
#: The pickup group is lazy, so the split lands on the *first* direction word,
#: and both halves keep their commas: a normalized address reads "Cầu Thê Húc,
#: Hồ Hoàn Kiếm, Hà Nội" and splitting on punctuation would cut it apart.
#:
#: Known limit, shared with ``_BOTH``: a pickup whose own name contains a
#: direction word followed by a space ("Đường Về Nhà") splits early. Nothing is
#: booked before the agent reads the address back, so the customer sees it.
_PICKUP_THEN_DESTINATION = re.compile(
    r"\bđón\s+(?:tôi|em|anh|chị|mình)\b\s*(?:ở|tại|từ)?\s*(.+?)\s*,?\s+"
    r"(?:đi|đến|về|tới)\s+(.+)$",
    re.IGNORECASE,
)


#: The same opening with no destination named yet. The preposition is required:
#: without it "đón tôi lúc 8 giờ" would read a pickup time as a place.
_PICKUP_PHRASE = re.compile(
    r"\bđón\s+(?:tôi|em|anh|chị|mình)\b\s*(?:ở|tại|từ)\s+(.+)$",
    re.IGNORECASE,
)


_PICKUP_CORRECTION = re.compile(
    r"\b(?:đổi\s+)?điểm\s+đón(?:\s+mới)?\s+(?:là|sang|thành|ở)\s+(.+)$",
    re.IGNORECASE,
)


_DESTINATION_CORRECTION = re.compile(
    r"\b(?:đổi\s+)?điểm\s+đến(?:\s+mới)?\s+(?:là|sang|thành|ở)\s+(.+)$",
    re.IGNORECASE,
)


_CONTEXTUAL_CORRECTION = re.compile(
    r"\b(?:đổi|sửa)\s+(?:thành|sang|lại\s+(?:thành|sang))\s+(.+)$",
    re.IGNORECASE,
)


#: Words that point at an address without being part of one. Compared with
#: their diacritics intact, deliberately: stripping them collides "chợ" with
#: "cho" and "đất" with "đặt", so a market or a district would lose its own
#: name. "Số" is absent for the same reason — "Số 1 Tràng Tiền" is an address,
#: not a pointer to one.
_LEAD_WORDS = frozenset(
    {
        "ờ",
        "à",
        "ừ",
        "ừm",
        "ạ",
        "dạ",
        "vâng",
        "thì",
        "là",
        "thế",
        "tôi",
        "mình",
        "em",
        "anh",
        "chị",
        "muốn",
        "cần",
        "đi",
        "đến",
        "về",
        "tới",
        "từ",
        "đặt",
        "xe",
    }
)


#: Trailing Vietnamese politeness particles ("… Keangnam nhé ạ").
_TRAILING_PARTICLE = re.compile(
    r"(?:\s+(?:nhé|nha|nhá|ạ|à|với|luôn|giúp tôi|giùm tôi|đi))\s*[.,!?]*$",
    re.IGNORECASE,
)


_TRAILING_PUNCTUATION = re.compile(r"[.,!?]+$")

#: "… Hồ Gươm bằng xe bốn chỗ" - the vehicle belongs to the vehicle slot, not the address.
_TRAILING_VEHICLE = re.compile(r"\s+(?:bằng|với|dùng|đi bằng)\s+(?:xe|ô tô|oto)\b.*$", re.IGNORECASE)

#: Hesitation sounds a speech recogniser transcribes ("đi từ, ừm, VinUni").
_SPOKEN_FILLER = re.compile(r"(?:^|(?<=[\s,]))(?:ờ|ừm|ừ|ơ|ê|hmm|ờm)(?=[\s,.]|$)[,.]?", re.IGNORECASE)
_COMMA_AFTER_LEAD = re.compile(r"\b(từ|đến|tới|về)\s*,\s*", re.IGNORECASE)


#: "xe điện", "4 seater", "xe 16 chỗ" — a request for a car, never a place. Without
#: this, "tôi muốn đi xe điện" read as "đi" + a destination called "điện", and
#: the geocoder was sent a word that is not an address. Anchored on the whole
#: phrase so a street that merely contains "xe" ("Phố Xe Lửa") is untouched.
_VEHICLE_REQUEST = re.compile(
    r"^(?:(?:bằng|dùng|loại|đi bằng)\s+)?"
    r"(?:(?:xe|ô tô|oto)\s+(?:\d+|bốn|bảy|năm|sáu|máy|ôm|điện|tải|khách|buýt|bus|limousine|cao cấp|sang|tiết kiệm)\b"
    r"|taxi\b"
    r"|\d+\s*(?:chỗ|seater|seats?)\b"
    r"|(?:four|five|six|seven)[\s-]*seater\b)",
    re.IGNORECASE,
)


def _looks_like_vehicle_request(value: str) -> bool:
    return _VEHICLE_REQUEST.match(value.strip()) is not None


def _is_pointer(word: str) -> bool:
    return word.lower().strip(".,!?:;") in _LEAD_WORDS


def address_or_none(value: str) -> str | None:
    """A captured phrase, or ``None`` when it names no place.

    Leading pointers are dropped — "đến Times City" is Times City — and a
    phrase left with nothing but pointers is refused rather than searched for.
    Conservative on purpose: it gives up only when *every* word is one of a
    small known set, so a real address is never thrown away.
    """
    words = _trim_tail(value).split()
    while words:
        # Checked before each pointer is dropped: "xe điện" loses its "xe" as a
        # pointer and would otherwise be left as an address called "điện".
        if _looks_like_vehicle_request(" ".join(words)):
            return None
        if not _is_pointer(words[0]):
            break
        words = words[1:]
    # The loop above has already dropped every leading pointer, so a phrase
    # made entirely of them arrives here empty.
    if not words:
        return None
    return " ".join(words)


def _clean_spoken(utterance: str) -> str:
    """Whitespace, hesitation sounds and the comma a pause leaves after "từ"."""
    text = _SPOKEN_FILLER.sub(" ", utterance)
    text = _COMMA_AFTER_LEAD.sub(r"\1 ", text)
    return re.sub(r"\s+", " ", text).strip()


def _trim_tail(value: str) -> str:
    # A semicolon ends the address; what follows ("; đặt giúp tôi") is another request.
    result = _TRAILING_PUNCTUATION.sub("", value.split(";")[0].strip())
    result = _TRAILING_VEHICLE.sub("", result).strip()
    while True:
        stripped = _TRAILING_PARTICLE.sub("", result).strip()
        if stripped == result:
            return result
        result = stripped


def extract_addresses(utterance: str) -> ExtractedAddresses:
    """Pulls a route out of an utterance — "từ X đến Y", or "đón tôi ở X, đi Y".

    Anything it cannot parse comes back as ``None`` — the agent then asks a
    focused question instead of guessing (``AGENTS.md``: never invent or
    silently correct an address).
    """
    cleaned = _clean_spoken(utterance)

    both = _BOTH.search(cleaned)
    if both:
        return ExtractedAddresses(address_or_none(both.group(1)), address_or_none(both.group(2)))

    # After "từ X đến Y" so that phrasing keeps priority, and before the slot
    # corrections, which never carry a pronoun after "đón" and so cannot match.
    phrase = _PICKUP_THEN_DESTINATION.search(cleaned)
    if phrase:
        return ExtractedAddresses(address_or_none(phrase.group(1)), address_or_none(phrase.group(2)))

    pickup_correction = _PICKUP_CORRECTION.search(cleaned)
    if pickup_correction:
        return ExtractedAddresses(address_or_none(pickup_correction.group(1)), None)

    destination_correction = _DESTINATION_CORRECTION.search(cleaned)
    if destination_correction:
        return ExtractedAddresses(None, address_or_none(destination_correction.group(1)))

    destination_only = _DESTINATION_ONLY.search(cleaned)
    if destination_only:
        return ExtractedAddresses(None, address_or_none(destination_only.group(1)))

    # Checked after the destination so "từ X đến Y" never reaches here, and
    # before giving up so "đi từ Hồ Gươm" fills the slot it actually named.
    pickup_only = _PICKUP_ONLY.search(cleaned)
    if pickup_only:
        return ExtractedAddresses(address_or_none(pickup_only.group(1)), None)

    pickup_phrase = _PICKUP_PHRASE.search(cleaned)
    if pickup_phrase:
        return ExtractedAddresses(address_or_none(pickup_phrase.group(1)), None)

    return ExtractedAddresses(None, None)


def extract_contextual_correction(utterance: str) -> str | None:
    """Extracts the new value when the active confirmation supplies the slot.

    For example, while confirming a destination, ``đổi thành VinUni`` means
    replace that destination. Outside an active confirmation this value is not
    assigned to either slot, so the function itself deliberately returns no
    slot kind.
    """
    cleaned = re.sub(r"\s+", " ", utterance).strip()
    match = _CONTEXTUAL_CORRECTION.search(cleaned)
    return address_or_none(match.group(1)) if match else None
