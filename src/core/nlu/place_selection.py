"""Grounded selection of place candidates from what the customer said."""

from __future__ import annotations

import re
import time
from typing import Literal

from src.core.domain.draft import BookingDraft
from src.core.domain.places import PlaceCandidate
from src.core.domain.types import BookingTarget
from src.core.nlu.confirmation import _normalize_confirmation


def can_auto_select_place(candidates: list[object]) -> bool:
    """Auto-select only one deterministic exact/alias gazetteer result.

    Fuzzy results and landmarks with multiple pickup points remain explicit
    clarification turns because a location is a booking-critical entity.
    """

    return len(candidates) == 1 and getattr(candidates[0], "provider", None) in {
        "local_gazetteer",
        "local_landmark_mock_exact",
    }


_CANDIDATE_NUMBER_TOKENS: dict[str, int] = {
    "1": 0,
    "mot": 0,
    "nhat": 0,
    "2": 1,
    "hai": 1,
    "3": 2,
    "ba": 2,
    "4": 3,
    "bon": 3,
    "tu": 3,
    "5": 4,
    "nam": 4,
}


_SHORT_CANDIDATE_SELECTION = re.compile(
    r"^(?:(?:toi|minh)\s+)?(?:(?:chon|lay)\s+)?(?:(?:phuong\s+an|lua\s+chon)\s+)?"
    r"(?:(?:so|thu)\s+)?(1|2|3|4|5|mot|hai|ba|bon|tu|nam|nhat)$"
)


_LEADING_CANDIDATE_SELECTION = re.compile(
    r"^(?:(?:toi|minh)\s+)?(?:(?:chon|lay)\s+)?(?:(?:phuong\s+an|lua\s+chon)\s+)?"
    r"(?:(?:so|thu)\s+)?(?P<ordinal>1|2|3|4|5|mot|hai|ba|bon|tu|nam|nhat)\b"
)


_ORDINAL_MENTION_PATTERN = re.compile(r"\b(?:(?:so|thu)\s+)?(?P<ordinal>1|2|3|4|5|mot|hai|ba|bon|tu|nam|nhat)\b")


_RESELECTION_CUE_PATTERN = re.compile(r"\b(?:nham|chon lai|doi lai)\b")


_RESELECTION_CONFIRMATIONS = frozenset({"dung", "dung roi", "vang", "chinh xac", "xac nhan"})


OrdinalReselectionAction = Literal["select", "confirm", "reopen"]


_ORDINAL_RESELECTION_WINDOW_SECONDS = 20.0


def _candidate_for_ordinal(
    draft: BookingDraft,
    target: BookingTarget,
    ordinal: str,
) -> PlaceCandidate | None:
    index = _CANDIDATE_NUMBER_TOKENS.get(ordinal)
    candidates = draft.pickup_candidates if target == "pickup" else draft.destination_candidates
    return candidates[index] if index is not None and index < len(candidates) else None


def grounded_candidate_reselection(
    draft: BookingDraft,
    user_text: str,
) -> tuple[OrdinalReselectionAction, BookingTarget, PlaceCandidate | None] | None:
    """Resolve immediate ordinal corrections without letting the LLM guess the slot."""

    normalized = _normalize_confirmation(user_text)
    mentions = list(_ORDINAL_MENTION_PATTERN.finditer(normalized))
    cues = list(_RESELECTION_CUE_PATTERN.finditer(normalized))
    next_field = draft.next_required_field()
    active_target: BookingTarget | None = None
    if next_field == "pickup" and draft.pickup_candidates:
        active_target = "pickup"
    elif next_field == "destination" and draft.destination_candidates:
        active_target = "destination"
    selection_age = (
        time.time() - draft.last_selected_candidate_at if draft.last_selected_candidate_at is not None else None
    )
    last_selection_is_recent = selection_age is not None and 0 <= selection_age <= _ORDINAL_RESELECTION_WINDOW_SECONDS
    recent_target = draft.last_selected_candidate_target if last_selection_is_recent else None
    if cues:
        mentions_before_cue = any(mention.end() <= cues[0].start() for mention in mentions)
        preferred_target = active_target if mentions_before_cue else recent_target
        target = draft.pending_reselection_target or preferred_target or active_target or recent_target
    else:
        target = draft.pending_reselection_target or active_target or recent_target
    if target is None:
        return None

    if cues:
        last_cue_end = cues[-1].end()
        corrected_mentions = [mention for mention in mentions if mention.start() >= last_cue_end]
        if not corrected_mentions:
            return "reopen", target, None
        candidate = _candidate_for_ordinal(
            draft,
            target,
            corrected_mentions[-1].group("ordinal"),
        )
        return ("select", target, candidate) if candidate is not None else None

    if not mentions:
        return None
    last_ordinal = mentions[-1].group("ordinal")
    candidate = _candidate_for_ordinal(draft, target, last_ordinal)
    if candidate is None:
        return None
    repeated_last = sum(mention.group("ordinal") == last_ordinal for mention in mentions) >= 2
    pending_same_candidate = (
        draft.pending_reselection_target == target and draft.pending_reselection_place_id == candidate.place_id
    )
    if repeated_last or pending_same_candidate:
        return "select", target, candidate
    if active_target is None or len(mentions) > 1:
        return "confirm", target, candidate
    return None


def is_candidate_reselection_confirmation(draft: BookingDraft, user_text: str) -> bool:
    """Confirm only a staged candidate change, never the booking itself."""

    return (
        draft.pending_reselection_target is not None
        and draft.pending_reselection_place_id is not None
        and _normalize_confirmation(user_text) in _RESELECTION_CONFIRMATIONS
    )


def grounded_ordinal_selection(
    draft: BookingDraft,
    user_text: str,
) -> tuple[BookingTarget, PlaceCandidate] | None:
    """Resolve a short ordinal only against the active server-owned candidate list."""

    normalized = _normalize_confirmation(user_text)
    match = _SHORT_CANDIDATE_SELECTION.fullmatch(normalized)
    # Recompute from slot state so persisted/stale pointers can never make a
    # destination ordinal skip an unresolved pickup.
    next_field = draft.next_required_field()
    target: BookingTarget | None = next_field if next_field in {"pickup", "destination"} else None
    if match is None or target is None:
        return None
    candidates = draft.pickup_candidates if target == "pickup" else draft.destination_candidates
    index = _CANDIDATE_NUMBER_TOKENS[match.group(1)]
    if index >= len(candidates):
        return None
    return target, candidates[index]


def grounded_ordinal_selection_in_labeled_turn(
    draft: BookingDraft,
    user_text: str,
    labelled_places: dict[BookingTarget, str],
) -> tuple[BookingTarget, PlaceCandidate] | None:
    """Resolve a leading ordinal before applying other explicitly labelled slots.

    This supports one self-correcting turn such as ``chọn số 1 là điểm đón,
    nhưng điểm đến phải là Hồ Gươm`` without allowing arbitrary long speech to
    take ownership of the active candidate list.
    """

    if not labelled_places:
        return None
    match = _LEADING_CANDIDATE_SELECTION.match(_normalize_confirmation(user_text))
    next_field = draft.next_required_field()
    target: BookingTarget | None = next_field if next_field in {"pickup", "destination"} else None
    if match is None or target is None:
        return None
    candidate = _candidate_for_ordinal(draft, target, match.group("ordinal"))
    return (target, candidate) if candidate is not None else None


def _candidate_surfaces(draft: BookingDraft, target: BookingTarget, candidate: PlaceCandidate) -> set[str]:
    query = draft.pickup_query if target == "pickup" else draft.destination_query
    normalized_query = _normalize_confirmation(query or "")
    normalized_name = _normalize_confirmation(candidate.display_name)
    surfaces = {normalized_name, _normalize_confirmation(candidate.address)}
    if normalized_query and normalized_name.endswith(normalized_query):
        short_name = normalized_name[: -len(normalized_query)].strip()
        if short_name:
            surfaces.add(short_name)
    return {surface for surface in surfaces if len(surface) >= 3}


def _surface_is_negated(normalized_text: str, surface: str) -> bool:
    return bool(re.search(rf"\bkhong\s+(?:phai\s+)?(?:la\s+)?{re.escape(surface)}\b", normalized_text))


def grounded_named_place_selection(
    draft: BookingDraft,
    user_text: str,
) -> tuple[BookingTarget, PlaceCandidate] | None:
    """Match exactly one saved candidate name while respecting explicit negation."""

    normalized = _normalize_confirmation(user_text)
    matches: dict[tuple[BookingTarget, str], PlaceCandidate] = {}
    for target, candidates in (
        ("pickup", draft.pickup_candidates),
        ("destination", draft.destination_candidates),
    ):
        current = draft.pickup if target == "pickup" else draft.destination
        for candidate in candidates:
            surfaces = _candidate_surfaces(draft, target, candidate)
            if not any(surface in normalized and not _surface_is_negated(normalized, surface) for surface in surfaces):
                continue
            if current is not None and current.place_id == candidate.place_id and "chon" not in normalized:
                continue
            matches[(target, candidate.place_id)] = candidate
    if len(matches) != 1:
        return None
    (target, _), candidate = next(iter(matches.items()))
    return target, candidate
