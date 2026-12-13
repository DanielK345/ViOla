"""Detect explicit and contextual changes to an in-progress booking."""

from __future__ import annotations

import re
import unicodedata

from src.core.domain.draft import BookingDraft
from src.core.domain.types import BookingField
from src.core.domain.vehicle import vehicle_spoken_label
from src.core.nlu.confirmation import _normalize_confirmation
from src.core.nlu.place_query import is_valid_place_query
from src.core.nlu.route_extraction import (
    _ASR_CUTOFF_FRAGMENT_PATTERN,
    _BARGE_IN_PREFIX_PATTERN,
    _SPOKEN_FILLER_PATTERN,
    extract_labeled_booking_places,
)
from src.core.nlu.token_utils import _find_token_sequence, _tokens_start_with, _trim_trailing_non_entity_clause
from src.core.nlu.vehicle import grounded_vehicle_selection

_CHANGE_CUE = r"(?:đổi|sửa|thay\s+đổi|thay|chuyển|cập\s+nhật)"


_CHANGE_FIELD = (
    r"(?P<field>điểm\s+đón|điểm\s+đi|nơi\s+đón|"
    r"điểm\s+đến|nơi\s+đến|đích\s+đến|loại\s+xe)"
)


_CHANGE_PATTERNS = (
    re.compile(
        rf"\b{_CHANGE_CUE}\s+(?:(?:cho|giúp)\s+(?:tôi|mình)\s+)?"
        rf"{_CHANGE_FIELD}(?=\s|[:,]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b{_CHANGE_FIELD}\s+{_CHANGE_CUE}(?=\s|[:,]|$)",
        re.IGNORECASE,
    ),
)


_CHANGE_LINKS = ("là", "thành", "sang", "qua")


def _normalize_change_field(value: str) -> str:
    """Canonicalize a captured field across Unicode case and whitespace variants."""

    normalized = unicodedata.normalize("NFC", value).casefold()
    return " ".join(normalized.split())


def _clean_booking_change_transcript(value: str) -> str:
    """Remove bounded interruption noise without changing meaningful words."""

    compact = " ".join(unicodedata.normalize("NFC", value).split())[:1_000]
    compact = _BARGE_IN_PREFIX_PATTERN.sub("", compact, count=1)
    compact = _ASR_CUTOFF_FRAGMENT_PATTERN.sub(" ", compact)
    compact = _SPOKEN_FILLER_PATTERN.sub(" ", compact)
    return " ".join(compact.split())


def _consume_change_link(value: str) -> str:
    """Consume one standalone linker without treating an address prefix as a linker."""

    remainder = value.lstrip(" ,:")
    folded = unicodedata.normalize("NFC", remainder).casefold()
    for link in _CHANGE_LINKS:
        if folded == link:
            return ""
        if folded.startswith(f"{link} "):
            return remainder[len(link) :].lstrip(" ,:")
    return remainder


_CHANGE_FIELD_TARGETS: dict[str, BookingField] = {
    "điểm đón": "pickup",
    "điểm đi": "pickup",
    "nơi đón": "pickup",
    "điểm đến": "destination",
    "nơi đến": "destination",
    "đích đến": "destination",
    "loại xe": "vehicle_type",
}


def extract_explicit_booking_change(value: str) -> tuple[BookingField, str] | None:
    """Extract one explicit slot replacement without correcting the ASR text."""

    compact = _clean_booking_change_transcript(value)
    for pattern in _CHANGE_PATTERNS:
        match = pattern.search(compact)
        if match is None:
            continue
        field = _CHANGE_FIELD_TARGETS.get(_normalize_change_field(match.group("field")))
        if field is None:
            continue
        replacement = _trim_trailing_non_entity_clause(_consume_change_link(compact[match.end() :]))
        if not replacement:
            return None

        # Validate place queries to prevent invalid single-word or filler words
        if field in ("pickup", "destination"):
            if not is_valid_place_query(replacement):
                return None

        return field, replacement
    return None


_CONTRAST_NEGATION_TOKENS = ("khong", "phai")


_CONTRAST_REPLACEMENT_TOKENS = ("ma", "la")


_CONTEXT_CHANGE_CUE_TOKEN_SEQUENCES = (
    ("doi",),
    ("sua",),
    ("chuyen",),
    ("thay",),
    ("cap", "nhat"),
)


_CONTEXT_CHANGE_LINK_TOKEN_SEQUENCES = (
    ("thanh",),
    ("sang",),
    ("qua",),
)


def _current_booking_surface_field(
    draft: BookingDraft,
    value: str,
) -> BookingField | None:
    """Resolve one old value against current slots without guessing from candidates."""

    normalized = _normalize_confirmation(value)
    if not normalized:
        return None
    surfaces: dict[BookingField, tuple[str | None, ...]] = {
        "pickup": (
            draft.pickup_query,
            draft.pickup.display_name if draft.pickup is not None else None,
            draft.pickup.address if draft.pickup is not None else None,
        ),
        "destination": (
            draft.destination_query,
            draft.destination.display_name if draft.destination is not None else None,
            draft.destination.address if draft.destination is not None else None,
        ),
        "vehicle_type": (
            draft.vehicle_query,
            vehicle_spoken_label(draft.vehicle_type),
        ),
    }
    matches = {
        field
        for field, values in surfaces.items()
        if any(surface and _normalize_confirmation(surface) == normalized for surface in values)
    }
    return next(iter(matches)) if len(matches) == 1 else None


def extract_contextual_booking_change(
    draft: BookingDraft,
    value: str,
) -> tuple[BookingField, str, str] | None:
    """Ground contrastive or ``CUE OLD LINK NEW`` speech to one current slot."""

    compact = _clean_booking_change_transcript(value)
    raw_tokens = tuple(cleaned for token in compact.split() if (cleaned := token.strip(" ,.!?;:")))
    folded_tokens = tuple(_normalize_confirmation(token) for token in raw_tokens)
    previous_value = ""
    replacement = ""

    contrast_link = _find_token_sequence(
        folded_tokens,
        (_CONTRAST_REPLACEMENT_TOKENS,),
    )
    if contrast_link is not None:
        replacement_marker, replacement_sequence = contrast_link
        negation_markers = [
            index
            for index in range(replacement_marker)
            if _tokens_start_with(folded_tokens, index, _CONTRAST_NEGATION_TOKENS)
        ]
        if negation_markers:
            negation_marker = negation_markers[-1]
            previous_value = " ".join(
                raw_tokens[negation_marker + len(_CONTRAST_NEGATION_TOKENS) : replacement_marker]
            ).strip()
            replacement = _trim_trailing_non_entity_clause(
                " ".join(raw_tokens[replacement_marker + len(replacement_sequence) :])
            )

    if not previous_value or not replacement:
        change_link = _find_token_sequence(
            folded_tokens,
            _CONTEXT_CHANGE_LINK_TOKEN_SEQUENCES,
        )
        if change_link is None:
            return None
        linker_marker, linker_sequence = change_link
        cue_markers = [
            (index, sequence)
            for index in range(linker_marker)
            for sequence in _CONTEXT_CHANGE_CUE_TOKEN_SEQUENCES
            if _tokens_start_with(folded_tokens, index, sequence)
        ]
        if not cue_markers:
            return None
        cue_marker, cue_sequence = cue_markers[-1]
        previous_value = " ".join(raw_tokens[cue_marker + len(cue_sequence) : linker_marker]).strip()
        replacement = _trim_trailing_non_entity_clause(" ".join(raw_tokens[linker_marker + len(linker_sequence) :]))

    if not previous_value or not replacement:
        return None
    field = _current_booking_surface_field(draft, previous_value)
    if field in {"pickup", "destination"} and not is_valid_place_query(replacement):
        return None
    return (field, replacement, previous_value) if field is not None else None


def has_booking_change_intent(draft: BookingDraft, value: str) -> bool:
    """Detect a slot correction before the turn can be treated as confirmation."""

    return (
        extract_explicit_booking_change(value) is not None
        or extract_contextual_booking_change(draft, value) is not None
        or bool(extract_labeled_booking_places(value))
        or grounded_vehicle_selection(draft, value) is not None
    )
