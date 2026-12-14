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


#: The words that, on their own, say "yes, book it". Spelled with diacritics so
#: that "đắt" (expensive) is not "đặt" (book) and "vô dụng" is not "đúng".
_ACCEPT_WORDS = frozenset(
    {
        "ok", "oke", "okie", "okay", "okey", "yes", "yeah", "yep",
        "được", "vâng", "dạ", "ừ", "ừa", "đúng", "chuẩn", "chính", "xác", "nhận",
        "đồng", "ý", "chốt", "đặt",
    }
)  # fmt: skip

#: Courtesy and glue that may surround a yes without changing what it means.
_ACCEPT_GLUE = frozenset(
    {
        "rồi", "đi", "luôn", "nhé", "nha", "nhỉ", "ạ", "giúp", "tôi", "em", "mình", "anh", "chị",
        "xe", "chuyến", "này", "cho", "và", "cảm", "ơn", "vậy",
    }
)  # fmt: skip

_MAX_ACCEPTANCE_WORDS = 8
_WORD = re.compile(r"[^\W_]+")


def _ascii_form(word: str) -> str:
    decomposed = unicodedata.normalize("NFKD", word.replace("đ", "d"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


_ACCEPT_ASCII = frozenset(_ascii_form(word) for word in _ACCEPT_WORDS)
_GLUE_ASCII = frozenset(_ascii_form(word) for word in _ACCEPT_GLUE)


def _is_whole_turn(utterance: str, accept: frozenset[str], accept_ascii: frozenset[str]) -> bool:
    """Every word is in ``accept`` or is courtesy, and at least one is in ``accept``."""
    if "?" in utterance:
        return False
    words = _WORD.findall(unicodedata.normalize("NFC", utterance).casefold())
    if not words or len(words) > _MAX_ACCEPTANCE_WORDS:
        return False

    def known(word: str) -> str | None:
        if word in accept:
            return "accept"
        if word in _ACCEPT_GLUE:
            return "glue"
        if word.isascii():
            if word in accept_ascii:
                return "accept"
            if word in _GLUE_ASCII:
                return "glue"
        return None

    kinds = [known(word) for word in words]
    return None not in kinds and "accept" in kinds


#: Said to "do you want me to transfer you?". "Có" is a plain yes *there* and
#: nowhere else — at the fare offer it would be read as an answer to a question
#: nobody asked — so it lives in its own set rather than in ``_ACCEPT_WORDS``.
_HANDOFF_YES_WORDS = _ACCEPT_WORDS | frozenset(
    {"có", "chuyển", "nối", "kết", "tổng", "đài", "viên", "nhân", "người", "thật"}
)
_HANDOFF_YES_ASCII = frozenset(_ascii_form(word) for word in _HANDOFF_YES_WORDS)

#: "Thử lại", "để tôi nói lại": the customer wants another go. Checked before
#: any yes, because "ừ để tôi thử lại" is a no.
_RETRY_CUES = re.compile(
    r"thử\s+lại|thu\s+lai|nói\s+lại|noi\s+lai|làm\s+lại|lam\s+lai|để\s+(?:em|tôi|mình)\s+(?:nói|thử)|"
    r"de\s+(?:em|toi|minh)\s+(?:noi|thu)|không\s+cần|khong\s+can|khỏi|khoi|chưa\s+cần|chua\s+can|"
    r"không\s+muốn|khong\s+muon"
)
_BARE_NO = frozenset({"không", "khong", "ko", "thôi", "thoi", "chưa", "chua", "đừng", "dung"})


def accepts_handoff_offer(utterance: str) -> bool:
    """A whole-turn yes to "shall I transfer you to an operator?"."""
    if _RETRY_CUES.search(unicodedata.normalize("NFC", utterance).casefold()):
        return False
    return _is_whole_turn(utterance, _HANDOFF_YES_WORDS, _HANDOFF_YES_ASCII)


def declines_handoff_offer(utterance: str) -> bool:
    """A no, or a request to try again. Anything with real content is neither."""
    text = unicodedata.normalize("NFC", utterance).casefold()
    if _RETRY_CUES.search(text):
        return True
    words = _WORD.findall(text)
    return bool(words) and len(words) <= _MAX_ACCEPTANCE_WORDS and any(w in _BARE_NO for w in words) and all(
        w in _BARE_NO or w in _ACCEPT_GLUE or w in {"cần", "can", "sao", "đâu", "dau"} for w in words
    )


def is_plain_acceptance(utterance: str) -> bool:
    """True only when the *whole* turn is a yes to the quote.

    ``detect_affirmation`` finds a yes-word anywhere in the sentence, which is
    right for "đúng rồi" at a read-back and wrong at the point of no return:
    "ừ để tôi hỏi chồng", "đồ vô dụng" ("dụng" is "dung" is "đúng") and "đúng
    là đắt thật" all booked a real ride. Here every word must be a yes-word or
    courtesy, at least one must be a yes-word, and a question mark means it is
    a question. Anything else is not refused, only not acted on — the caller
    re-reads the quote, which costs a few seconds instead of a wrong booking.

    Typed text without diacritics is accepted by its plain spelling; text that
    has diacritics is compared as written, which is what keeps "đắt" apart from
    "đặt".
    """
    return _is_whole_turn(utterance, _ACCEPT_WORDS, _ACCEPT_ASCII)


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


_RETURN_CUES = re.compile(
    r"(không|khỏi|đừng|thôi|hủy|huỷ|bỏ)\s+(cần\s+)?(chuyển|nối|gọi)?\s*(cho\s+)?(tổng\s*đài|nhân\s*viên|người)"
    r"|(hủy|huỷ|bỏ|dừng)\s+(việc\s+|yêu\s+cầu\s+)?(chuyển|nối)"
    r"|(không|khỏi|đừng)\s+(cần\s+)?(chuyển|nối)\s+(nữa|đâu)"
    r"|quay\s+(lại|về)\s+(với\s+)?(trợ\s*lý|bạn|em|ai|máy)"
    r"|(tôi|mình|em|anh|chị)\s+(tự|sẽ\s+tự)\s+(đặt|làm)"
    r"|(tiếp\s+tục|đặt\s+tiếp|làm\s+tiếp)\s*(đặt\s+xe|việc|nhé|đi)?",
)
_HOLD_CUES = re.compile(r"(giữ|chờ|đợi)\s+(máy|tổng\s*đài|nhân\s*viên)|đang\s+chờ|còn\s+(chờ|đợi)")


def asks_to_return_to_assistant(utterance: str) -> bool:
    """While waiting for an operator, does the customer want the assistant back?

    Deliberately about the *waiting*: "không cần tổng đài nữa", "tôi tự đặt",
    "quay lại trợ lý". A customer who is only asking how long it will take, or
    saying "chờ" to be told to hold, is not leaving the queue.
    """
    text = unicodedata.normalize("NFC", utterance).casefold()
    if _HOLD_CUES.search(text) and not _RETURN_CUES.search(text):
        return False
    return bool(_RETURN_CUES.search(text))
