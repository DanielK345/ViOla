"""Explicit booking confirmation, extra-driver requests and abandonment detection."""

from __future__ import annotations

import re
import unicodedata

_REQUIRED_BOOKING_CONFIRMATION_PHRASE = "tôi xác nhận đặt xe"


_MIN_BOOKING_CONFIRMATION_WORDS = 4


_CONFIRMATION_CORE_PHRASES = (
    "xac nhan dat xe",
    "xac nhan dat chuyen",
    "dong y dat xe",
    "dong y dat chuyen",
    "dung roi dat xe",
    "dat xe giup toi",
    "dat xe cho toi",
)


_ADDITIONAL_REQUEST_MARKERS = (
    " nhung ",
    " tuy nhien ",
    " dong thoi ",
    " kem theo ",
    " va hay ",
    " voi yeu cau ",
    " nho tai xe ",
    " bao tai xe ",
)


_ALLOWED_CONFIRMATION_PREFIX_TOKENS = frozenset(
    {"toi", "vang", "dung", "roi", "xin", "hoan", "toan", "da", "ok"}
)


_ALLOWED_CONFIRMATION_SUFFIX_TOKENS = frozenset(
    {"nay", "nhe", "a", "giup", "toi", "luon", "di", "cho", "minh", "roi", "va", "cam", "on", "ban"}
)


def _normalize_confirmation(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    normalized = " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())
    return normalized.replace("xac nhan dap xe", "xac nhan dat xe")


def _confirmation_core_span(normalized: str) -> tuple[int, int] | None:
    matches = (
        (normalized.find(phrase), phrase)
        for phrase in _CONFIRMATION_CORE_PHRASES
        if phrase in normalized
    )
    start, phrase = min(matches, default=(-1, ""), key=lambda item: item[0])
    return (start, start + len(phrase)) if start >= 0 else None


def has_additional_driver_request(value: str) -> bool:
    """Reject confirmation turns that also contain a driver instruction."""

    normalized = _normalize_confirmation(value)
    padded = f" {normalized} "
    if any(marker in padded for marker in _ADDITIONAL_REQUEST_MARKERS):
        return True
    core_span = _confirmation_core_span(normalized)
    if core_span is None:
        return False
    start, end = core_span
    prefix_tokens = normalized[:start].split()
    suffix_tokens = normalized[end:].split()
    return any(token not in _ALLOWED_CONFIRMATION_PREFIX_TOKENS for token in prefix_tokens) or any(
        token not in _ALLOWED_CONFIRMATION_SUFFIX_TOKENS for token in suffix_tokens
    )


def is_explicit_confirmation(value: str) -> bool:
    normalized = _normalize_confirmation(value)
    tokens = normalized.split()
    if len(tokens) < _MIN_BOOKING_CONFIRMATION_WORDS:
        return False
    if {"khong", "chua", "huy", "thoi"}.intersection(tokens):
        return False
    if has_additional_driver_request(normalized):
        return False
    return _confirmation_core_span(normalized) is not None


def is_booking_abandonment_request(value: str) -> bool:
    """Recognize an explicit request to stop an unfinished booking draft."""

    normalized = _normalize_confirmation(value)
    return any(
        phrase in normalized
        for phrase in (
            "khong dat nua",
            "thoi khong dat",
            "dung dat nua",
            "bo dat xe",
            "huy yeu cau dat xe",
            "khong muon dat xe nua",
        )
    )
