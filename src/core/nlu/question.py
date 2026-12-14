"""Questions a customer asks in the middle of a booking.

"Xe 7 chỗ giá bao nhiêu?", "bao lâu xe tới?", "có những loại xe nào?", "có xe 7
chỗ không?" are not answers to whatever the agent last asked. Read as answers
they did damage: the vehicle in the sentence was *chosen*, and the "có" in the
last one confirmed the address being read back.

Each pattern is a whole-sentence shape, not a keyword, so a street called "Phố
Giá" or a place with "bao" in it is not a question.
"""

from __future__ import annotations

import re
from enum import StrEnum

from src.core.engine.domain.text import normalize_query


class QuestionKind(StrEnum):
    PRICE = "PRICE"
    ETA = "ETA"
    MENU = "MENU"
    AVAILABILITY = "AVAILABILITY"


_PRICE = re.compile(
    r"\bbao nhieu\b"
    r"|\bgia\s+(?:la|the nao|sao|bao|ra sao|ca|tien)\b"
    r"|\bcuoc(?:\s+phi)?\s+(?:la|the nao|sao|bao)\b"
    r"|\b(?:cho biet|hoi|xem|tinh)\s+(?:giup\s+)?(?:gia|cuoc)\b"
    r"|\btien xe\b"
)

_ETA = re.compile(
    r"\bbao lau\b"
    r"|\bmay phut\b"
    r"|\b(?:khi nao|bao gio|luc nao)\b.*\b(?:xe|toi|den)\b.*\b(?:toi|den|duoc)\b"
    r"|\b(?:toi|den)\s+(?:lau|nhanh|som|kip)\b"
    r"|\bxe\b.*\b(?:toi|den)\b.*\b(?:chua|lau)\b"
)

_MENU = re.compile(
    r"\bco\s+(?:nhung\s+|may\s+)?(?:loai|kieu)\b"
    r"|\bco\s+(?:nhung\s+)?xe\s+(?:nao|gi)\b"
    r"|\b(?:loai|kieu)\s+xe\s+nao\b"
    r"|\bcac\s+loai\s+xe\b"
    r"|\bxe\s+nao\s+(?:co|duoc)\b"
)

#: "Có xe 7 chỗ không?", "ở đây có xe máy không?". Anchored at the end: a
#: sentence that merely contains "có" and "không" in the middle is not this.
_AVAILABILITY = re.compile(r"\bco\b.*\b(?:xe|o to|oto|seater|cho|taxi)\b.*\bkhong(?:\s+(?:a|nhe|nha|vay|the))*\s*$")


def detect_question(utterance: str) -> QuestionKind | None:
    text = normalize_query(utterance)
    if not text:
        return None
    if _MENU.search(text):
        return QuestionKind.MENU
    if _PRICE.search(text):
        return QuestionKind.PRICE
    if _ETA.search(text):
        return QuestionKind.ETA
    if _AVAILABILITY.search(text):
        return QuestionKind.AVAILABILITY
    return None
