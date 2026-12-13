"""Vietnamese text normalization.

Lives in the domain because both the geocoder fixture and the conversation
policy need the same answer to "are these the same words?". Two copies would
drift, and the drift would show up as an address that matches when spoken one
way and not another.

Mirrors ``normalizeQuery`` in ``web-v2/src/api/fake/geocoder-data.ts``.
"""

from __future__ import annotations

import re
import unicodedata

_WHITESPACE = re.compile(r"\s+")
_PUNCTUATION = re.compile(r"[^\w\s]")


def normalize_query(value: str) -> str:
    """Lowercase, strip diacritics and punctuation, collapse whitespace.

    ``đ`` has no combining form, so NFD leaves it intact; it is replaced
    explicitly, exactly as the client does.
    """
    if not value:
        return ""
    swapped = value.translate({0x110: "D", 0x111: "d"})
    decomposed = unicodedata.normalize("NFD", swapped)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    # Punctuation becomes a space so adjacent words do not get joined.
    spaced = _PUNCTUATION.sub(" ", unicodedata.normalize("NFC", stripped).lower())
    return _WHITESPACE.sub(" ", spaced).strip()
