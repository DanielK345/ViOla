"""PII helpers.

Phone numbers, names, precise locations, transcripts and trip details are PII
(``AGENTS.md``). Nothing in the API may put a raw value into a log, analytics
call, URL or persisted record — everything goes through here first.

Behaviour is kept identical to ``web-v2/src/lib/pii.ts`` so a value masked on
one side of the boundary is not re-masked differently on the other.
"""

from __future__ import annotations

import re
from typing import Any

_NON_DIGIT = re.compile(r"\D")
_DIGIT_RUN = re.compile(r"(?:\+?84|0)(?:[\s.\-]?\d){8,10}")
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PAYMENT_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_NATIONAL_ID = re.compile(r"(?<!\d)\d{9}(?:\d{3})?(?!\d)")
_ADDRESS_LABEL = re.compile(
    r"\b(?:địa\s*chỉ|dia\s*chi)\s*(?::|là|la)\s*[^,.;!?\n]+",
    re.IGNORECASE,
)
_STREET_ADDRESS = re.compile(
    r"\b(?:số|so)\s*\d{1,5}\s+[^,.;!?\n]+",
    re.IGNORECASE,
)
_PII_KEY = re.compile(r"phone|address|name|transcript|audio|token|secret", re.IGNORECASE)

REDACTED = "[redacted]"


def mask_phone(phone: str) -> str:
    """``0901234567`` -> ``0901***567``. Returns ``''`` for empty input."""
    digits = _NON_DIGIT.sub("", phone)
    if len(digits) < 6:
        return "***" if digits else ""
    return f"{digits[:4]}***{digits[-3:]}"


def redact_text(text: str) -> str:
    """Redact PII patterns before text reaches transcript storage or logs.

    Address detection intentionally requires an explicit label value or a
    street-number form. Free-form Vietnamese place names are too ambiguous to erase safely;
    they remain in the separately authorized structured booking context.
    """
    redacted = _EMAIL.sub(REDACTED, text)
    redacted = _ADDRESS_LABEL.sub(REDACTED, redacted)
    redacted = _STREET_ADDRESS.sub(REDACTED, redacted)
    redacted = _PAYMENT_CARD.sub(REDACTED, redacted)
    redacted = _NATIONAL_ID.sub(REDACTED, redacted)
    return _DIGIT_RUN.sub(lambda match: mask_phone(match.group(0)), redacted)


def safe_log_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Safe payload for structured logging.

    Keeps correlation ids, drops anything that could identify the customer.
    """
    out: dict[str, Any] = {}
    for key, value in fields.items():
        if _PII_KEY.search(key):
            out[key] = REDACTED
            continue
        out[key] = redact_text(value) if isinstance(value, str) else value
    return out
