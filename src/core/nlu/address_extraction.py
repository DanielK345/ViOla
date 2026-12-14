"""Reads pickup and destination out of a Vietnamese utterance."""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.core.nlu.barge_in import strip_barge_in_opener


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


#: "điểm đón là A", "đổi điểm đến sang B", in any number and any order.
#:
#: One pattern finds every label and the text between two labels is that
#: label's value. The two single-label patterns this replaces each ran to the
#: end of the sentence, so "đổi điểm đón thành A và điểm đến thành B" gave the
#: pickup the value "A và điểm đến thành B" — and the geocoder, handed B inside
#: it, moved the pickup to the destination.
_PLACE_LABEL = re.compile(
    r"\b(?:(?:đổi|sửa|chuyển)\s+)?(?P<kind>điểm\s+(?:đón|đi|đến)|nơi\s+(?:đón|đến)|đích\s+đến)"
    r"(?:\s+mới)?\s+(?:là|sang|thành|ở|tại)\b",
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
        "giúp",
        "giùm",
        "nhé",
        "nha",
    }
)


#: Trailing Vietnamese politeness particles ("… Keangnam nhé ạ") and the
#: connective left dangling where a second request was cut off ("… Bạch Mai và").
_TRAILING_PARTICLE = re.compile(
    r"(?:\s+(?:nhé|nha|nhá|ạ|à|với|luôn|giúp tôi|giùm tôi|đi|và|rồi|còn|xong))\s*[.,!?]*$",
    re.IGNORECASE,
)


_TRAILING_PUNCTUATION = re.compile(r"[.,!?]+$")

#: "… Hồ Gươm bằng xe bốn chỗ" - the vehicle belongs to the vehicle slot, not the address.
#:
#: Three shapes: the preposition form ("bằng xe …", "bằng 4 seater"), the
#: trailing apposition after a comma (", 4 seater", ", xe 7 chỗ"), and the
#: English seat word. The comma is required for the bare form so that a place
#: with a number in its own name ("Ngõ 4 chỗ cũ") is not cut.
_SEAT_COUNT = r"(?:\d+|bốn|bảy|năm|sáu|four|five|six|seven)"
_TRAILING_VEHICLE = re.compile(
    r"\s+(?:bằng|với|dùng|đi bằng)\s+(?:(?:xe|ô tô|oto|taxi)\b|" + _SEAT_COUNT + r"[\s-]*(?:chỗ|seater|seats?)\b).*$"
    r"|\s*,\s*(?:xe\s+|loại\s+xe\s+)?" + _SEAT_COUNT + r"[\s-]*(?:chỗ|seater|seats?)\b.*$",
    re.IGNORECASE,
)

#: What a customer says after the place when they are *correcting*, not naming:
#: "Bạch Mai thay vì Hồ Gươm", "Nội Bài và đổi xe sang 7 chỗ". Everything from
#: the marker on is another thought, and left in it was sent to the geocoder as
#: part of the address — so "đổi điểm đón thành A và điểm đến thành B" resolved
#: the pickup to B.
_TRAILING_CLAUSE = re.compile(
    r"\s+(?:thay vì|chứ không phải|chứ không|không phải là|không phải)\b.*$"
    r"|\s*[,;]?\s+(?:và|rồi|còn|xong)\s+(?:đổi|chuyển|sửa|chọn|lấy|điểm|nơi|đích|xe|loại)\b.*$"
    r"|\s*,\s*(?:điểm|nơi|đích)\s+(?:đón|đi|đến|đích)\b.*$"
    r"|\s+(?:điểm|nơi|đích)\s+(?:đón|đi|đến)\b.*$",
    re.IGNORECASE,
)

#: Hesitation sounds a speech recogniser transcribes ("đi từ, ừm, VinUni").
#:
#: Elongated forms are the common ones in real speech ("uhhhh", "ờờờ"), and the
#: English "uh/um/uhm" turns up because many customers code-switch. Whole tokens
#: only (the lookarounds), so "Umbrella Coffee" and "Êm Ái" keep their names.
_SPOKEN_FILLER = re.compile(
    r"(?:^|(?<=[\s,]))(?:ờ+m*|ừ+m*|ơ+|ê+|ưm+|ậm+|hừm+|h?m{2,}|hmm+|u+h+m*|u+m+|e+r+m*|e+h+|a+h+m*)(?=[\s,.]|$)[,.]?",
    re.IGNORECASE,
)
#: "đến ... uh ... Times City": the pause the recogniser writes as dots.
_ELLIPSIS = re.compile(r"\.{2,}|…")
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


#: "không biết", "chịu", "để xem": an answer to "where?" that names no place.
#: Once a bare reply is searched for (a slot whose lookup failed accepts one),
#: these would otherwise go to the geocoder and be answered with a made-up hit
#: or another "not found". Whole phrase only, so "Không Quân" is untouched.
_NO_ANSWER = re.compile(
    r"(?:không|chẳng|chưa)(?:\s+(?:biết|nhớ|rõ|có|chắc|nói|muốn))?(?:\s+(?:nữa|đâu|ạ|nhé))*"
    r"|(?:tôi\s+)?(?:chịu|quên(?:\s+rồi)?|để\s+(?:xem|tôi\s+xem|sau)|thôi|kệ)(?:\s+(?:đi|nhé|ạ|rồi))*",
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
    place = " ".join(words)
    if _NO_ANSWER.fullmatch(place.strip(" .,!?")):
        return None
    return place


def _clean_spoken(utterance: str) -> str:
    """Whitespace, hesitation sounds and the comma a pause leaves after "từ"."""
    text = _ELLIPSIS.sub(" ", utterance)
    text = _SPOKEN_FILLER.sub(" ", text)
    # Removing a filler between two commas leaves ", ,"; one comma is the pause.
    text = re.sub(r"(?:\s*,){2,}", ",", text)
    text = _COMMA_AFTER_LEAD.sub(r"\1 ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return strip_barge_in_opener(text)


def _trim_tail(value: str) -> str:
    # A semicolon ends the address; what follows ("; đặt giúp tôi") is another request.
    result = _TRAILING_PUNCTUATION.sub("", value.split(";")[0].strip())
    result = _TRAILING_VEHICLE.sub("", result).strip()
    result = _TRAILING_CLAUSE.sub("", result).strip()
    result = _TRAILING_VEHICLE.sub("", result).strip()
    while True:
        stripped = _TRAILING_PARTICLE.sub("", result).strip()
        if stripped == result:
            return result
        result = stripped


def _labelled_places(cleaned: str) -> ExtractedAddresses | None:
    """Every ``điểm đón …`` / ``điểm đến …`` in the turn, each with its own value.

    ``None`` when the turn carries no label, so the looser readings still get a
    chance. A label whose value is empty or a vehicle phrase contributes
    nothing rather than a guess; when the same label appears twice the later
    one wins, because that is how a spoken self-correction reads.
    """
    labels = list(_PLACE_LABEL.finditer(cleaned))
    if not labels:
        return None

    pickup: str | None = None
    destination: str | None = None
    for index, label in enumerate(labels):
        stop = labels[index + 1].start() if index + 1 < len(labels) else len(cleaned)
        value = address_or_none(cleaned[label.end() : stop].strip(" ,;"))
        if value is None:
            continue
        if re.match(r"điểm\s+(?:đón|đi)|nơi\s+đón", label.group("kind"), re.IGNORECASE):
            pickup = value
        else:
            destination = value
    return ExtractedAddresses(pickup, destination)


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

    labelled = _labelled_places(cleaned)
    if labelled is not None:
        return labelled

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


#: "đổi điểm đón", "sửa lại điểm đến giúp tôi", "đổi loại xe" — asking to change
#: something without saying to what. Returned as slot names so the machine can
#: ask for the new value instead of repeating the old offer back.
_CHANGE_REQUEST = re.compile(
    r"\b(?:đổi|sửa|thay|chỉnh|chọn\s+lại)(?:\s+lại)?\s+(?:cái\s+|lại\s+)?"
    r"(?P<what>điểm\s+(?:đón|đi|đến)|nơi\s+(?:đón|đến)|đích\s+đến|(?:loại\s+)?xe\b)",
    re.IGNORECASE,
)


def detect_change_requests(utterance: str) -> list[str]:
    """Which of ``pickup`` / ``destination`` / ``vehicle`` the customer wants changed.

    Order is the order they were said. Empty when the turn asks for no change.
    The caller decides what to do when the turn also *carries* a new value:
    this function only reports what was asked about.
    """
    cleaned = _clean_spoken(utterance)
    found: list[str] = []
    for match in _CHANGE_REQUEST.finditer(cleaned):
        what = re.sub(r"\s+", " ", match.group("what").lower())
        if what.startswith("điểm đến") or what in {"nơi đến", "đích đến"}:
            kind = "destination"
        elif what.startswith(("điểm đón", "điểm đi", "nơi đón")):
            kind = "pickup"
        else:
            kind = "vehicle"
        if kind not in found:
            found.append(kind)
    return found


#: "không phải Times City mà là Nội Bài" — names both the wrong place and the
#: right one. The wrong one tells us *which* slot, so the customer need not say
#: "điểm đến" at all.
_REPLACEMENT = re.compile(
    r"\b(?:chứ\s+)?không\s+phải\s+(?P<old>.+?)\s*,?\s+mà\s+(?:là|ở|tại)\s+(?P<new>.+)$",
    re.IGNORECASE,
)


def extract_replacement(utterance: str) -> tuple[str, str] | None:
    """``(wrong, right)`` from "không phải A mà là B", or ``None``."""
    match = _REPLACEMENT.search(_clean_spoken(utterance))
    if match is None:
        return None
    old, new = address_or_none(match.group("old")), address_or_none(match.group("new"))
    return (old, new) if old and new else None
