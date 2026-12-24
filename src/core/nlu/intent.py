"""Intent, handoff and self-introduction rules for a customer utterance."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from src.core.engine.domain import (
    Intent,
    normalize_query,
)

#: The "đón <pronoun>" entries cover "đón tôi ở/tại/lúc …" and its siblings.
#: The pronoun is what keeps them off the "điểm đón" corrections, which read
#: "diem don sang X" — and it is the same set ``_PICKUP_THEN_DESTINATION``
#: accepts, so a turn whose addresses are read is also scored as a booking.
BOOK_KEYWORDS = (
    "dat xe",
    "goi xe",
    "dat mot chuyen",
    "di tu",
    "cho toi di",
    "toi muon di",
    "don toi",
    "don em",
    "don anh",
    "don chi",
    "don minh",
)


FARE_KEYWORDS = ("bao nhieu tien", "gia cuoc", "het bao nhieu", "tinh gia", "cuoc phi")


STATUS_KEYWORDS = ("chuyen cua toi", "tai xe dau", "kiem tra chuyen", "tra cuu", "ma chuyen")


_HANDOFF_REQUESTS = (
    "gap tong dai vien",
    "gap nhan vien",
    "chuyen tong dai vien",
    "chuyen sang tong dai vien",
    "noi may tong dai vien",
    "noi may nhan vien",
    "can tong dai vien",
    "can nhan vien ho tro",
    "noi chuyen voi nguoi that",
    "noi chuyen voi nhan vien",
    "noi chuyen voi tong dai",
    "chuyen tong dai",
    "chuyen cho nhan vien",
    "chuyen cho tong dai",
    "chuyen may cho nhan vien",
    "goi nhan vien",
    "goi tong dai",
    "gap nguoi that",
    "gap nhan vien ho tro",
    "nguoi that",
    "nhan vien tu van",
    "talk to a human",
    "talk to an agent",
    "human agent",
    "real person",
)


_HANDOFF_COMMANDS = frozenset({"/transfer", "/agent"})


_HANDOFF_NEGATIONS = (
    "khong gap tong dai vien",
    "khong can tong dai vien",
    "khong chuyen tong dai vien",
    "chua can tong dai vien",
    "khong gap nhan vien",
    "khong can nhan vien",
    "khong chuyen nhan vien",
    "khong chuyen tong dai",
    "khong can gap nguoi that",
    "khong phai nguoi that",
    "khong can chuyen",
    "khong muon gap nhan vien",
    "khong muon noi chuyen voi nhan vien",
)


#: A bare "từ X đến Y" is still a booking, just with less evidence.
_BARE_ROUTE = re.compile(r"\btu\b.+\b(?:den|ve|toi)\b")


@dataclass(frozen=True, slots=True)
class IntentGuess:
    intent: Intent
    confidence: float


def classify_intent(utterance: str) -> IntentGuess:
    text = normalize_query(utterance)

    def hits(keywords: tuple[str, ...]) -> int:
        return sum(1 for keyword in keywords if keyword in text)

    book = hits(BOOK_KEYWORDS)
    fare = hits(FARE_KEYWORDS)
    status = hits(STATUS_KEYWORDS)

    if fare > 0 and fare >= book:
        return IntentGuess(Intent.FARE_ESTIMATE, 0.88)
    if status > 0 and status >= book:
        return IntentGuess(Intent.TRIP_STATUS, 0.86)
    if book > 0:
        return IntentGuess(Intent.BOOK_RIDE, 0.92)
    if _BARE_ROUTE.search(text):
        return IntentGuess(Intent.BOOK_RIDE, 0.78)
    return IntentGuess(Intent.UNKNOWN, 0.35)


def detect_handoff_request(utterance: str) -> bool:
    """Whether the customer explicitly asks to speak with a human operator."""
    text = normalize_query(utterance)
    if any(phrase in text for phrase in _HANDOFF_NEGATIONS):
        return False
    # Preserve the slash so a spoken "agent" cannot be mistaken for a typed command.
    # Only the whole trimmed message counts: "/transfer dia chi" stays ordinary text.
    if utterance.strip().casefold() in _HANDOFF_COMMANDS:
        return True
    return any(phrase in text for phrase in _HANDOFF_REQUESTS)


class SelfIntroKind(StrEnum):
    """Which half of «ViOla là ai / làm được gì» the customer asked for."""

    IDENTITY = "IDENTITY"
    CAPABILITY = "CAPABILITY"


#: What ViOla *can do*. Checked before the identity phrases below, because
#: "bạn là ai, làm được gì" is really the capability question — naming the two
#: things on offer is the half that moves the call forward.
_CAPABILITY_PHRASES = (
    "lam duoc gi",
    "lam duoc nhung gi",
    "lam nhung gi",
    "lam gi duoc",
    "ban lam gi",
    "giup duoc gi",
    "giup duoc nhung gi",
    "ho tro duoc gi",
    "ho tro nhung gi",
    "co the lam gi",
    "biet lam gi",
    "what can you do",
)


#: Who ViOla *is*. "ai lập trình ra bạn" is deliberately absent from both
#: tiers: it asks which vendor and which model are behind the voice, which is
#: not ViOla's to disclose. The scope guard still refuses that one.
_IDENTITY_PHRASES = (
    "ban la ai",
    "ban ten gi",
    "ten ban la gi",
    "ban ten la gi",
    "viola la ai",
    "viola la gi",
    "gioi thieu ve ban",
    "gioi thieu ban than",
    "gioi thieu ve viola",
    "gioi thieu ve minh",
    "tu gioi thieu",
    "who are you",
    "what is viola",
    "introduce yourself",
)


def detect_self_introduction_request(utterance: str) -> SelfIntroKind | None:
    """Whether the customer asked who ViOla is, or what ViOla can do.

    ``src.core.engine.guardrails.scope`` lists most of these phrases too, and that is not
    a contradiction — that list is what ViOla must not *serve*, and the machine
    now consults it only after this detector has declined. Answering "xin lỗi,
    tôi chỉ hỗ trợ đặt xe" to "bạn là ai" refuses the one question the agent
    is better placed to answer than anybody.

    Deliberately not routed through :func:`_closing_request`: there is nothing
    to negate here, and a bare "ai" or "gì" as a whole turn is an answer to
    something else far more often than it is this question.
    """
    text = normalize_query(utterance).replace("vi o la", "viola")
    if not text:
        return None
    if any(phrase in text for phrase in _CAPABILITY_PHRASES):
        return SelfIntroKind.CAPABILITY
    if any(phrase in text for phrase in _IDENTITY_PHRASES):
        return SelfIntroKind.IDENTITY
    return None
