"""Repeat, end-call and cancel-ride requests."""

from __future__ import annotations

from src.core.engine.domain import (
    normalize_query,
)

#: Asking the agent to say its question again.
#:
#: While a slot is open, every turn that is not caught by a guard is treated as
#: an answer — ``_pending_lookups`` hands the whole utterance to the geocoder,
#: filtered only by :func:`address_or_none`, which by design lets through
#: anything that is not purely prepositions. So "nhắc lại" reached the geocoder
#: and came back as **"Ban nhạc Lai Anh Thuận"**: a band, set as the pickup.
#: A request to repeat is not an answer, and it must be recognised before the
#: extractor ever sees it.
_REPEAT_REQUESTS = frozenset(
    {
        "nhac lai",
        "noi lai",
        "doc lai",
        "lap lai",
        "nhac lai cau hoi",
        "noi lai cau hoi",
        "khong nghe ro",
        "nghe khong ro",
        "khong nghe thay",
        "chua nghe ro",
        "gi co",
        "sao co",
        "noi gi",
        "noi gi co",
        "alo",
    }
)


#: Dropped from the front of a meta-request. Who is being addressed, and
#: whether they said "I want to", does not change what is being asked.
_FILLER_LEADING = frozenset(
    {
        "ban",
        "anh",
        "chi",
        "em",
        "minh",
        "cau",
        "viola",
        "oi",
        "a",
        "day",
        "toi",
        "co",
        "chu",
        "muon",
        "can",
        "thoi",
    }
)


#: Dropped from the end. Politeness, and the several ways to say "again".
_FILLER_TRAILING = frozenset(
    {
        "giup",
        "gium",
        "ho",
        "cho",
        "toi",
        "em",
        "minh",
        "tao",
        "voi",
        "di",
        "nhe",
        "nha",
        "nhi",
        "a",
        "ah",
        "duoc",
        "khong",
        "ko",
        "cai",
        "lan",
        "nua",
        "chut",
        "ti",
        "xiu",
        "ty",
        "chut xiu",
        "day",
        "de",
        "coi",
        "xem",
        "nghe",
    }
)


def _meta_core(utterance: str) -> str:
    """The utterance with address terms and politeness stripped off both ends.

    Shared by the three meta-request detectors below so they agree on what
    counts as filler. Each of them then matches the result **whole**: see
    :func:`detect_repeat_request` for why a substring match is not an option.
    """
    words = normalize_query(utterance).split()
    while words and words[0] in _FILLER_LEADING:
        words = words[1:]
    while words and words[-1] in _FILLER_TRAILING:
        words = words[:-1]
    return " ".join(words)


def detect_repeat_request(utterance: str) -> bool:
    """Whether the customer is asking to hear the question again.

    Matches the **whole** turn, never a substring. Substring matching would be
    the same mistake in reverse: "Ngõ 12 Nhạc Lai" — or any address that merely
    contains one of these words — would stop being an address. A caller asking
    for a repeat says only that, so requiring the whole turn costs nothing and
    cannot swallow a real answer.

    Bare interjections are deliberately absent. "hả" normalises to ``ha``, and
    so does "Hà"; one letter should not decide between a repeat and a place.
    """
    core = _meta_core(utterance)
    return bool(core) and core in _REPEAT_REQUESTS


#: Ending the call, matched **anywhere in the turn**.
#:
#: The repeat detector matches whole turns only, and copying that here was a
#: mistake measured against real speech: 13 of 22 natural phrasings missed
#: ("cho tôi kết thúc cuộc gọi", "hủy chuyến này", "mình kết thúc cuộc gọi ở
#: đây nhé"), and a miss is not a no-op — the sentence goes to the geocoder and
#: comes back as a place.
#:
#: Substring matching is safe *here* and not there because the cost is not
#: symmetric. A false positive costs one question the customer answers with
#: "không"; a false negative installs an address nobody said, which is the
#: invariant `AGENTS.md` forbids breaking. Every phrase below is multi-word and
#: cannot occur inside a Vietnamese address.
_END_CALL_PHRASES = (
    "ket thuc cuoc goi",
    "ket thuc goi",
    "ket thuc cuoc noi chuyen",
    "dung cuoc goi",
    "cup may",
    "gac may",
    "tat may",
    "ngat may",
    "khong goi nua",
    "khong noi nua",
)


#: Calling off the ride, also matched anywhere in the turn. Kept apart from
#: ending the call because the two mean different things once a ride exists —
#: see :func:`detect_cancel_ride_request`.
_CANCEL_RIDE_PHRASES = (
    "huy chuyen",
    "huy don",
    "huy xe",
    "huy cuoc xe",
    "huy dat xe",
    "huy viec dat",
    "bo chuyen",
    "khong dat xe",
    "khong dat nua",
    "khong muon dat",
    "khong di nua",
    "khoi dat",
)


#: Short enough to be an answer to something else, so these must be the entire
#: turn.
#:
#: "dừng gọi" is absent from both tiers, and it is the one worth explaining:
#: it normalises to ``dung goi`` and so does **"đúng gọi"** — ``đúng`` and
#: ``dừng`` lose their diacritics to the same string. As a substring it ends a
#: call on "đúng rồi, gọi xe giúp tôi"; even as a whole turn the filler
#: stripper trims "đúng gọi cho tôi" down to it. Nothing is lost by dropping
#: it — "dừng cuộc gọi" is on the phrase list above and is unambiguous.
#: "chào bạn" and "chào nhé" are deliberately absent. A bare "chào" opens a
#: call as often as it closes one, and asking a caller who has just said hello
#: whether they want to hang up is the wrong first impression. "tạm biệt" only
#: ever ends one.
_END_CALL_WHOLE = frozenset({"ket thuc", "khong goi", "tam biet"})


_CANCEL_RIDE_WHOLE = frozenset({"huy", "khong dat", "bo chuyen nay"})


#: Checked before everything else, because every phrase above appears inside
#: its own refusal. "Không hủy chuyến đâu nhé" contains "hủy chuyến".
_CLOSING_NEGATIONS = (
    "khong huy",
    "chua huy",
    "dung huy",
    "khoan huy",
    "khong phai huy",
    "khong muon huy",
    "khong ket thuc",
    "chua ket thuc",
    "khong muon ket thuc",
    "dung ket thuc",
    "khong cup may",
    "dung cup may",
    "khong bo chuyen",
)


def _closing_request(utterance: str, phrases: tuple[str, ...], whole: frozenset[str]) -> bool:
    """Shared shape: a key phrase anywhere, or a short one as the whole turn."""
    text = normalize_query(utterance)
    if not text:
        return False
    if any(negation in text for negation in _CLOSING_NEGATIONS):
        return False
    if any(phrase in text for phrase in phrases):
        return True
    return _meta_core(utterance) in whole


def detect_end_call_request(utterance: str) -> bool:
    """Whether the customer is asking to hang up.

    A request, not an answer — so like the repeat guard this has to be caught
    before the extractor, or "kết thúc cuộc gọi" is handed to the geocoder and
    comes back as a place. Unlike the repeat guard, acting on it is one-way,
    so the machine asks before it obeys (``machine._ask_to_end``).
    """
    return _closing_request(utterance, _END_CALL_PHRASES, _END_CALL_WHOLE)


def detect_cancel_ride_request(utterance: str) -> bool:
    """Whether the customer is calling off the ride.

    Deliberately separate from :func:`detect_end_call_request`. Before a ride
    exists the two amount to the same thing and the machine treats them alike.
    **After** one exists they do not: ViOla has no way to cancel a booked ride
    — there is no such tool and no such command — so answering "vâng, đã hủy"
    would tell the customer a car is not coming when it is. That case goes to
    a human (``HandoffReason.UNSUPPORTED_REQUEST``).
    """
    return _closing_request(utterance, _CANCEL_RIDE_PHRASES, _CANCEL_RIDE_WHOLE)
