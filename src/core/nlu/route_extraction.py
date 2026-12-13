"""Extract pickup/destination from one utterance, including labeled forms."""

from __future__ import annotations

import re
import unicodedata

from src.core.domain.types import BookingTarget
from src.core.nlu.confirmation import _normalize_confirmation
from src.core.nlu.place_query import is_valid_place_query
from src.core.nlu.token_utils import _tokens_start_with, _trim_trailing_non_entity_clause

_SPOKEN_FILLER_PATTERN = re.compile(
    r"\b(?:ờ+|ơ+|ừm+|ừ+|ậm+|ưm+|hừm+|mmm+|à+)\b[,\s]*",
    re.IGNORECASE,
)


_BARGE_IN_PREFIX_PATTERN = re.compile(
    r"^(?:(?:ờ+|ơ+|ừm+|ừ+|ậm+|ưm+|hừm+|mmm+|à+|"
    r"khoan(?:\s+đã)?|đợi(?:\s+đã)?|chờ(?:\s+(?:đã|chút))?)[\s,.!?;:-]*)+",
    re.IGNORECASE,
)


_ASR_CUTOFF_FRAGMENT_PATTERN = re.compile(
    r"(?<!\S)[^\s,.!?;:]{1,8}-+(?=[\s,.!?;:]|$)",
    re.IGNORECASE,
)


_MAX_ROUTE_TRANSCRIPT_CHARS = 2_000


_ROUTE_START_MARKERS = (" đi từ ", " đi từ, ", " từ ", " từ, ")


_ROUTE_DESTINATION_MARKERS = (" tới ", " đến ")


_ROUTE_END_MARKERS = (
    " bằng xe ",
    " bằng ô tô ",
    " với xe ",
    " với ô tô ",
    ".",
    "!",
    "?",
    ";",
)


def _first_marker(
    value: str,
    markers: tuple[str, ...],
    *,
    start: int = 0,
) -> tuple[int, str] | None:
    """Find the earliest fixed marker in linear bounded text."""

    found = ((position, marker) for marker in markers if (position := value.find(marker, start)) >= 0)
    return min(found, key=lambda match: (match[0], -len(match[1])), default=None)


def extract_complete_route(value: str) -> tuple[str, str] | None:
    """Extract a bounded Vietnamese route without backtracking regex captures."""

    bounded = value[:_MAX_ROUTE_TRANSCRIPT_CHARS]
    compact = " ".join(_SPOKEN_FILLER_PATTERN.sub(" ", bounded).split())
    padded = f" {compact} "
    folded = padded.casefold()

    route_start = _first_marker(folded, _ROUTE_START_MARKERS)
    if route_start is None:
        return None
    pickup_start = route_start[0] + len(route_start[1])
    destination_marker = _first_marker(
        folded,
        _ROUTE_DESTINATION_MARKERS,
        start=pickup_start,
    )
    if destination_marker is None:
        return None

    destination_start = destination_marker[0] + len(destination_marker[1])
    route_end = _first_marker(folded, _ROUTE_END_MARKERS, start=destination_start)
    destination_end = route_end[0] if route_end is not None else len(padded) - 1
    pickup = padded[pickup_start : destination_marker[0]].strip(" ,")[:200]
    destination = padded[destination_start:destination_end].strip(" ,")[:200]
    if not pickup or not destination:
        return None

    # Validate extracted queries to prevent invalid single-word or filler words
    if not is_valid_place_query(pickup) or not is_valid_place_query(destination):
        return None

    return pickup, destination


_LABELED_PLACE_FIELD = (
    r"(?:điểm\s+đón|điểm\s+đi|nơi\s+đón|"
    r"điểm\s+đến|nơi\s+đến|đích\s+đến)"
)


_LABELED_PLACE_PATTERN = re.compile(
    rf"\b(?P<label>{_LABELED_PLACE_FIELD})\s*(?:(?:là|ở|tại)\s+)?"
    rf"(?P<value>[^.!?;]{{1,240}}?)(?=(?:\s*,\s*)?{_LABELED_PLACE_FIELD}\b|[.!?;]|$)",
    re.IGNORECASE,
)


_LABELED_PLACE_VALUE_PREFIXES = (
    ("phải", "là"),
    ("sẽ", "là"),
    ("là",),
    ("ở",),
    ("tại",),
    ("thành",),
    ("sang",),
)


_INVALID_LABELED_PLACE_VALUES = frozenset(
    {
        "la",
        "nhung",
        "phai",
        "phai la",
        "diem don",
        "diem den",
    }
)


def _clean_labeled_place_value(value: str) -> str:
    """Keep only a meaningful labelled place, never discourse/linker tokens."""

    raw_tokens = value.strip(" ,:").split()
    folded_tokens = tuple(_normalize_confirmation(token) for token in raw_tokens)
    for prefix in _LABELED_PLACE_VALUE_PREFIXES:
        normalized_prefix = tuple(_normalize_confirmation(token) for token in prefix)
        if _tokens_start_with(folded_tokens, 0, normalized_prefix):
            raw_tokens = raw_tokens[len(prefix) :]
            break
    place = _trim_trailing_non_entity_clause(" ".join(raw_tokens))
    normalized = _normalize_confirmation(place)
    if not normalized or normalized in _INVALID_LABELED_PLACE_VALUES:
        return ""

    # Use shared validator to reject filler words and invalid single-word queries
    if not is_valid_place_query(place):
        return ""

    return place[:200]


def extract_labeled_booking_places(value: str) -> dict[BookingTarget, str]:
    """Extract every explicitly labelled pickup/destination in one user turn."""

    places: dict[BookingTarget, str] = {}
    compact = " ".join(unicodedata.normalize("NFC", value[:1_000]).split())
    for match in _LABELED_PLACE_PATTERN.finditer(compact):
        label = " ".join(match.group("label").casefold().split())
        target: BookingTarget = "pickup" if label in {"điểm đón", "điểm đi", "nơi đón"} else "destination"
        place = _clean_labeled_place_value(match.group("value"))
        if place:
            places[target] = place
    return places
