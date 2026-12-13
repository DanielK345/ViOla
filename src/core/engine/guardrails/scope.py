"""Scope guard: refuse requests that are clearly not ride-booking or fare-quote.

``docs/specs/10-security.md`` §scope guard. The mentor's boundary for the MVP is
simple: *only answer ride-booking and fare-quote questions; refuse anything else
outright.* The extraction model cannot write a free-form answer, so an
out-of-scope question is already unanswerable — what is missing is a direct
refusal instead of re-asking, misreading the turn as a booking, or spending a
human operator on chit-chat.

This detector is deliberately **high precision, low recall**:

* The caller only consults it when the turn already has no booking/fare/status
  keyword (intent UNKNOWN), so a real booking mention always wins — "trời mưa
  đặt xe giúp tôi" proceeds as a booking.
* Rules are whole phrases, never bare words. In a ride-booking conversation
  almost any noun can be a destination ("đi xem phim", "đi mua sắm"), so only
  phrases that cannot be a destination are listed.
* A phrase the list misses costs nothing: the machine falls back to its normal
  ask-again → human path, which is no worse than today. A false positive costs
  one graceful refusal the customer can talk past ("Tôi chỉ hỗ trợ đặt xe và
  hỏi giá cước").
"""

from __future__ import annotations

import re
import unicodedata

_WHITESPACE = re.compile(r"\s+")

#: Whole phrases (normalized: lowercase, diacritics stripped — the same
#: normalization the conversation policy uses, so one spelling matches both
#: typed and STT text). Substring match, mirroring ``classify_intent``.
_OUT_OF_SCOPE_PHRASES: tuple[str, ...] = (
    # Weather.
    "thoi tiet",
    "du bao",
    "troi mua",
    "troi nang",
    "troi lanh",
    "troi nong",
    "nhiet do",
    # News.
    "tin tuc",
    "tin moi",
    "thoi su",
    # Identity and small talk.
    "ban la ai",
    "ban ten gi",
    "ban lam gi",
    "gioi thieu ve ban",
    "ai lap trinh ra ban",
    # Stories and music.
    "ke chuyen",
    "cau chuyen",
    "bai hat",
    "ca si",
    "hat cho toi",
    "loi bai hat",
    # General web.
    "google",
    # English, whole phrases only — a bare English word like "help" is too
    # easy to hear inside a real booking request.
    "what is the weather",
    "what's the weather",
    "tell me a joke",
    "who are you",
    "what can you do",
    "sing me a song",
    "sing a song",
)


def _normalize(value: str) -> str:
    lowered = value.lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", lowered)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _WHITESPACE.sub(" ", stripped).strip()


def is_out_of_scope(text: str) -> bool:
    """Whether the turn is a request this voice agent must not serve.

    Call this **only** after the conversation policy classified the turn as
    UNKNOWN — an utterance that mentions booking or fare at all is in scope and
    must win over any phrase below.
    """
    normalized = _normalize(text)
    if not normalized:
        return False
    return any(phrase in normalized for phrase in _OUT_OF_SCOPE_PHRASES)
