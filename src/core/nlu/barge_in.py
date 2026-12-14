"""What a customer says to cut the agent off, before the thing they came to say.

Speech is interrupted by sound, not by meaning: by the time the transcript
arrives, the customer has usually said "khoan đã" ("hold on") or "ừm" and then
the real instruction. Two things follow from that. The opener must not leak into
whatever is parsed after it, and an opener with *nothing* after it is a turn of
its own — the customer stopped the agent and is about to speak, so repeating the
last question over them would be the one wrong answer.
"""

from __future__ import annotations

import re

#: Hesitation sounds. Whole tokens only, so a name that merely begins with one
#: is untouched. "à" is here because this pattern is anchored to the start of the
#: turn (or the whole turn), where it is a sound and not part of a place. Elongations ("uhhhh", "ờờờ") are the usual form in real speech.
NOISE = r"(?:ờ+m*|ừ+m*|ơ+|ê+|à+|ưm+|ậm+|hừm+|h?m{2,}|u+h+m*|u+m+|e+r+m*|e+h+|a+h+m*)"

#: Words that stop someone. "đợi"/"chờ" need their particle ("đợi đã", "chờ chút")
#: because bare, "chờ xe ở bến" is about a taxi, not about waiting.
_STOP = r"(?:khoan(?:\s+đã)?|(?:đợi|chờ)\s+(?:đã|chút|tí|xíu)|dừng\s+lại|từ\s+từ|stop|wait|hold\s+on)"

_SEPARATOR = r"[\s,.!?;:\-…]*"

#: Only at the very start of the turn.
BARGE_IN_OPENER = re.compile(rf"^(?:(?:{_STOP}|{NOISE}){_SEPARATOR})+", re.IGNORECASE)

_ONLY = re.compile(rf"^(?:(?:{_STOP}|{NOISE}){_SEPARATOR})+$", re.IGNORECASE)
_HAS_STOP = re.compile(_STOP, re.IGNORECASE)


def strip_barge_in_opener(text: str) -> str:
    """The turn without its leading "khoan đã, ừm…"."""
    return BARGE_IN_OPENER.sub("", text.strip()).strip()


def is_barge_in_only(text: str) -> bool:
    """True when the turn is nothing but a stop word and hesitation.

    A stop word followed by anything real ("khoan đã, đổi điểm đến") is not
    barge-in-only: the rest is the instruction and is parsed as usual. A bare
    "ừm" is not either — it is hesitation, not a request to be heard, and it
    is an unreadable answer to whatever was asked, so the question's own retry
    budget applies to it.
    """
    stripped = text.strip()
    return bool(stripped) and _ONLY.match(stripped) is not None and _HAS_STOP.search(stripped) is not None
