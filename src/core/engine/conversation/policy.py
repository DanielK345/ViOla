"""Deterministic conversation policy.

Port of the frontend ``conversation-policy.ts`` (deleted in CP2) — this is
now the only copy. The LLM proposes intent and slot values; this module
decides what the agent is allowed to do next. Keeping it pure makes every
branch, including the escalation branches, testable without a socket.

The keyword matching here is a placeholder for a real extractor, not a claim
about Vietnamese understanding. It is deterministic and measurable, which is
what the MVP needs before an LLM is wired in (CP7).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from src.core.engine.domain import (
    AddressCandidate,
    CallSnapshot,
    Intent,
    ScheduleKind,
    SlotKind,
    VehicleOption,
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
)
_HANDOFF_COMMANDS = frozenset({"/transfer", "/agent"})
_HANDOFF_NEGATIONS = (
    "khong gap tong dai vien",
    "khong can tong dai vien",
    "khong chuyen tong dai vien",
    "chua can tong dai vien",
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
    text = normalize_query(utterance)
    if not text:
        return None
    if any(phrase in text for phrase in _CAPABILITY_PHRASES):
        return SelfIntroKind.CAPABILITY
    if any(phrase in text for phrase in _IDENTITY_PHRASES):
        return SelfIntroKind.IDENTITY
    return None


@dataclass(frozen=True, slots=True)
class ExtractedAddresses:
    pickup: str | None
    destination: str | None


_BOTH = re.compile(r"\btừ\s+(.+?)\s+(?:đến|về|tới)\s+(.+)$", re.IGNORECASE)
#: "đi từ X" is where the customer starts, not where they are going. Without
#: the lookahead, ``đi`` matched first and the whole of "từ Hồ Gươm" became the
#: destination — the trip pointed backwards and the preposition came with it.
_DESTINATION_ONLY = re.compile(r"\b(?:đến|về|tới|đi)\s+(?!từ\b)(.+)$", re.IGNORECASE)
_PICKUP_ONLY = re.compile(r"\btừ\s+(.+)$", re.IGNORECASE)

#: "Đón tôi ở A, đi B" — the other way a route arrives, and the one a customer
#: reaches for when they name where they are standing first.
#:
#: The pickup group is lazy, so the split lands on the *first* direction word,
#: and both halves keep their commas: a normalized address reads "Cầu Thê Húc,
#: Hồ Hoàn Kiếm, Hà Nội" and splitting on punctuation would cut it apart.
#:
#: Known limit, shared with ``_BOTH``: a pickup whose own name contains a
#: direction word followed by a space ("Đường Về Nhà") splits early. Nothing is
#: booked before the agent reads the address back, so the customer sees it.
_PICKUP_THEN_DESTINATION = re.compile(
    r"\bđón\s+(?:tôi|em|anh|chị|mình)\b\s*(?:ở|tại|từ)?\s*(.+?)\s*,?\s+"
    r"(?:đi|đến|về|tới)\s+(.+)$",
    re.IGNORECASE,
)
#: The same opening with no destination named yet. The preposition is required:
#: without it "đón tôi lúc 8 giờ" would read a pickup time as a place.
_PICKUP_PHRASE = re.compile(
    r"\bđón\s+(?:tôi|em|anh|chị|mình)\b\s*(?:ở|tại|từ)\s+(.+)$",
    re.IGNORECASE,
)
_PICKUP_CORRECTION = re.compile(
    r"\b(?:đổi\s+)?điểm\s+đón(?:\s+mới)?\s+(?:là|sang|thành|ở)\s+(.+)$",
    re.IGNORECASE,
)
_DESTINATION_CORRECTION = re.compile(
    r"\b(?:đổi\s+)?điểm\s+đến(?:\s+mới)?\s+(?:là|sang|thành|ở)\s+(.+)$",
    re.IGNORECASE,
)
_CONTEXTUAL_CORRECTION = re.compile(
    r"\b(?:đổi|sửa)\s+(?:thành|sang|lại\s+(?:thành|sang))\s+(.+)$",
    re.IGNORECASE,
)

#: Words that point at an address without being part of one. Compared with
#: their diacritics intact, deliberately: stripping them collides "chợ" with
#: "cho" and "đất" with "đặt", so a market or a district would lose its own
#: name. "Số" is absent for the same reason — "Số 1 Tràng Tiền" is an address,
#: not a pointer to one.
_LEAD_WORDS = frozenset(
    {
        "ờ",
        "à",
        "ừ",
        "ừm",
        "ạ",
        "dạ",
        "vâng",
        "thì",
        "là",
        "thế",
        "tôi",
        "mình",
        "em",
        "anh",
        "chị",
        "muốn",
        "cần",
        "đi",
        "đến",
        "về",
        "tới",
        "từ",
        "đặt",
        "xe",
    }
)

#: Trailing Vietnamese politeness particles ("… Keangnam nhé ạ").
_TRAILING_PARTICLE = re.compile(
    r"(?:\s+(?:nhé|nha|nhá|ạ|à|với|luôn|giúp tôi|giùm tôi|đi))\s*[.,!?]*$",
    re.IGNORECASE,
)
_TRAILING_PUNCTUATION = re.compile(r"[.,!?]+$")


def _is_pointer(word: str) -> bool:
    return word.lower().strip(".,!?:;") in _LEAD_WORDS


def address_or_none(value: str) -> str | None:
    """A captured phrase, or ``None`` when it names no place.

    Leading pointers are dropped — "đến Times City" is Times City — and a
    phrase left with nothing but pointers is refused rather than searched for.
    Conservative on purpose: it gives up only when *every* word is one of a
    small known set, so a real address is never thrown away.
    """
    words = _trim_tail(value).split()
    while words and _is_pointer(words[0]):
        words = words[1:]
    # The loop above has already dropped every leading pointer, so a phrase
    # made entirely of them arrives here empty.
    if not words:
        return None
    return " ".join(words)


def _trim_tail(value: str) -> str:
    result = _TRAILING_PUNCTUATION.sub("", value.strip())
    while True:
        stripped = _TRAILING_PARTICLE.sub("", result).strip()
        if stripped == result:
            return result
        result = stripped


def extract_addresses(utterance: str) -> ExtractedAddresses:
    """Pulls a route out of an utterance — "từ X đến Y", or "đón tôi ở X, đi Y".

    Anything it cannot parse comes back as ``None`` — the agent then asks a
    focused question instead of guessing (``AGENTS.md``: never invent or
    silently correct an address).
    """
    cleaned = re.sub(r"\s+", " ", utterance).strip()

    both = _BOTH.search(cleaned)
    if both:
        return ExtractedAddresses(address_or_none(both.group(1)), address_or_none(both.group(2)))

    # After "từ X đến Y" so that phrasing keeps priority, and before the slot
    # corrections, which never carry a pronoun after "đón" and so cannot match.
    phrase = _PICKUP_THEN_DESTINATION.search(cleaned)
    if phrase:
        return ExtractedAddresses(address_or_none(phrase.group(1)), address_or_none(phrase.group(2)))

    pickup_correction = _PICKUP_CORRECTION.search(cleaned)
    if pickup_correction:
        return ExtractedAddresses(address_or_none(pickup_correction.group(1)), None)

    destination_correction = _DESTINATION_CORRECTION.search(cleaned)
    if destination_correction:
        return ExtractedAddresses(None, address_or_none(destination_correction.group(1)))

    destination_only = _DESTINATION_ONLY.search(cleaned)
    if destination_only:
        return ExtractedAddresses(None, address_or_none(destination_only.group(1)))

    # Checked after the destination so "từ X đến Y" never reaches here, and
    # before giving up so "đi từ Hồ Gươm" fills the slot it actually named.
    pickup_only = _PICKUP_ONLY.search(cleaned)
    if pickup_only:
        return ExtractedAddresses(address_or_none(pickup_only.group(1)), None)

    pickup_phrase = _PICKUP_PHRASE.search(cleaned)
    if pickup_phrase:
        return ExtractedAddresses(address_or_none(pickup_phrase.group(1)), None)

    return ExtractedAddresses(None, None)


def extract_contextual_correction(utterance: str) -> str | None:
    """Extracts the new value when the active confirmation supplies the slot.

    For example, while confirming a destination, ``đổi thành VinUni`` means
    replace that destination. Outside an active confirmation this value is not
    assigned to either slot, so the function itself deliberately returns no
    slot kind.
    """
    cleaned = re.sub(r"\s+", " ", utterance).strip()
    match = _CONTEXTUAL_CORRECTION.search(cleaned)
    return address_or_none(match.group(1)) if match else None


#: Whole-word agreement. Ordered longest-first so "đúng rồi" wins over "đúng".
_AFFIRM = (
    "xac nhan dung",
    "xac nhan",
    "dung roi",
    "chinh xac",
    "dung vay",
    "chuan roi",
    "ok",
    "oke",
    "duoc",
    "vang",
    "u",
    "dung",
    "phai",
    "co",
)

_DENY = (
    "doi diem don",
    "doi diem den",
    "doi thanh",
    "doi sang",
    "sua thanh",
    "sua sang",
    "khong xac nhan",
    "chua xac nhan",
    "khong phai",
    "chua dung",
    "sai roi",
    "khong dung",
    "nham roi",
    "doi lai",
    "sua lai",
    "khong",
    "sai",
    "nham",
)


#: Tiểu từ cuối câu: lịch sự hoặc ngữ điệu, không mang nghĩa. «đúng không ạ»
#: phải đọc y như «đúng không» — mà người Việt gần như luôn nói kèm chúng.
#:
#: «u» (ừ) cố tình vắng mặt: nó nằm trong danh sách đồng ý, cắt đi là cắt mất
#: một câu trả lời thật.
_TRAILING_PARTICLES = frozenset({"a", "nhe", "nhi", "ha", "day"})


def _is_tag_question(words: list[str]) -> bool:
    """«đúng không», «phải không», «được không» — hỏi đuôi, không phải phủ định.

    Trong tiếng Việt vị trí của «không» quyết định nghĩa: đứng **trước** động
    từ thì phủ định («không đúng»), đứng **cuối** sau một mệnh đề khẳng định
    thì biến câu thành câu hỏi («đúng không?»). Danh sách phủ định lại chứa
    «khong» dưới dạng một từ đơn, nên nó bắt luôn cả vế sau — và «đúng không»
    bị đọc thành «không».

    Đó không phải chuyện lý thuyết. Khách nói «đúng rồi» để xác nhận địa chỉ,
    máy nhận dạng nghe ra «đúng không», và câu xác nhận bị hiểu ngược thành từ
    chối: máy hỏi lại đúng câu vừa hỏi. Khách càng trả lời thì càng bị hỏi lại.

    Hẹp có chủ ý: chỉ tính là hỏi đuôi khi bỏ chữ «không» cuối đi thì phần còn
    lại **tự nó** là một lời đồng ý. «sai không» không lọt (phần đầu là phủ
    định), «không» một mình cũng không (không có phần đầu nào cả), và «không
    ạ» — lời từ chối lịch sự — cũng vậy sau khi bỏ tiểu từ.
    """
    while words and words[-1] in _TRAILING_PARTICLES:
        words = words[:-1]
    if len(words) < 2 or words[-1] != "khong":
        return False
    head = " ".join(words[:-1])
    head_words = set(words[:-1])
    return any((phrase in head) if " " in phrase else (phrase in head_words) for phrase in _AFFIRM)


def detect_affirmation(utterance: str, *, tag_question_confirms: bool = False) -> bool | None:
    """Did the customer agree, disagree, or neither?

    ``None`` means neither, and that is the important case: a turn that is not
    an answer must not be read as one. Denial is checked first because "không
    đúng" contains "đúng".

    ``tag_question_confirms`` quyết định một câu hỏi đuôi («đúng không») được
    đọc là đồng ý hay là không trả lời gì. Mặc định là **không trả lời gì**, và
    chỉ đọc thành đồng ý ở đúng một chỗ: lúc máy vừa đọc lại địa chỉ và hỏi
    «… đúng không ạ?». Ở vị trí trả lời cho đúng câu hỏi đó, không còn nghĩa
    nào khác cho nó — hoặc khách đồng ý, hoặc máy nhận dạng nghe nhầm một lời
    đồng ý. Ở mọi chỗ khác nó vẫn là một câu hỏi, và một câu hỏi thì không
    chốt đơn và không cúp máy hộ ai.
    """
    text = normalize_query(utterance)
    tokens = text.split()
    words = set(tokens)

    if _is_tag_question(tokens):
        return True if tag_question_confirms else None

    for phrase in _DENY:
        if (phrase in text) if " " in phrase else (phrase in words):
            return False
    for phrase in _AFFIRM:
        if (phrase in text) if " " in phrase else (phrase in words):
            return True
    return None


#: Seat counts as people say them. Every one of these words means something
#: else on its own — "năm" is "year", "sáu" is a name — so a bare number is
#: never enough: "chỗ" has to follow.
#:
#: "tư" is deliberately absent. It strips to the same "tu" as "từ", so
#: "đón tôi từ chỗ cũ" would book a four-seater nobody asked for. Nothing is
#: lost: the spoken forms are "bốn chỗ" and "4 chỗ", not "tư chỗ".
_SEAT_WORDS = {
    "bon": 4,
    "4": 4,
    "nam": 5,
    "5": 5,
    "sau": 6,
    "6": 6,
    "bay": 7,
    "7": 7,
}

#: A seat count as spoken: the number word, then "chỗ" (diacritics stripped by
#: ``normalize_query``), then anything that is not another letter.
#:
#: The trailing ``(?![a-z])`` is the fix for a reported miss: STT ends a short
#: answer with punctuation, so "4 chỗ." tokenized as ``["4", "cho."]`` and an
#: equality check against "cho" failed — the customer answered and was asked
#: again. ``normalize_query`` now drops punctuation upstream (still mirroring the
#: web client's ``normalizeQuery``, which must not drift), so this boundary is
#: belt-and-braces rather than the only guard. ``\s*`` covers "4chỗ" from the
#: same source, and the leading boundary keeps the "2" in "xe 12 chỗ" from
#: reading as a seat count.
_SEAT_PHRASE = re.compile(r"(?:^|\s)(" + "|".join(sorted(_SEAT_WORDS, key=len, reverse=True)) + r")\s*cho(?![a-z])")

#: Label words shared by every car in the catalogue, so they name none of them.
_GENERIC_LABEL_WORDS = frozenset({"xe", "cho"})


def _distinctive_label_words(label: str) -> frozenset[str]:
    """The words of a label that actually single out *this* car.

    Digits are excluded on purpose: "4" turns up in half the addresses in Hà
    Nội, and matching on it would read "số 4 Trần Hưng Đạo" as a car choice.
    A label with nothing distinctive left ("Xe 4 chỗ") is matched by seat count
    instead.
    """
    return frozenset(
        word for word in normalize_query(label).split() if word.isalpha() and word not in _GENERIC_LABEL_WORDS
    )


def _names(word: str, text: str) -> bool:
    """Whether ``text`` contains ``word`` whole, not as part of a longer one."""
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def detect_vehicle(utterance: str, vehicles: Sequence[VehicleOption]) -> str | None:
    """Which vehicle the customer named, if any.

    Three readings, most specific first. The words that single out one car come
    before the full label, so "xe 4 chỗ tiết kiệm" reaches the economy car
    instead of stopping at the sedan whose whole label it happens to contain.
    Seat count comes last because several cars can share one.
    """
    text = normalize_query(utterance)

    for vehicle in vehicles:
        distinctive = _distinctive_label_words(vehicle.label)
        if distinctive and all(_names(word, text) for word in distinctive):
            return vehicle.id

    for vehicle in vehicles:
        if normalize_query(vehicle.label) in text:
            return vehicle.id

    seat_match = _SEAT_PHRASE.search(text)
    if seat_match is None:
        return None
    return _plainest_with_seats(_SEAT_WORDS[seat_match.group(1)], vehicles)


def _plainest_with_seats(seats: int, vehicles: Sequence[VehicleOption]) -> str | None:
    """The standard car with that many seats — "4 chỗ" is the sedan, not the eco.

    Several cars share a seat count, so a bare "4 chỗ" has to resolve to one of
    them. It resolves to the one with nothing distinctive in its name, because
    that is the plain car the customer asked for; the economy variant is reached
    by naming it ("xe tiết kiệm"). Left implicit this was catalogue order, which
    made a reordered catalogue change what a customer gets.
    """
    matching = [v for v in vehicles if v.seats == seats]
    if not matching:
        return None
    plain = next((v for v in matching if not _distinctive_label_words(v.label)), None)
    return (plain or matching[0]).id


class ActionKind(StrEnum):
    ASK_INTENT = "ASK_INTENT"
    ASK_PICKUP = "ASK_PICKUP"
    ASK_DESTINATION = "ASK_DESTINATION"
    DISAMBIGUATE = "DISAMBIGUATE"
    CONFIRM = "CONFIRM"
    ASK_VEHICLE = "ASK_VEHICLE"
    ASK_SCHEDULE = "ASK_SCHEDULE"
    READY = "READY"


@dataclass(frozen=True, slots=True)
class NextAction:
    kind: ActionKind
    slot: SlotKind | None = None


_ASK_FOR_SLOT = {
    SlotKind.PICKUP: ActionKind.ASK_PICKUP,
    SlotKind.DESTINATION: ActionKind.ASK_DESTINATION,
}


def next_action(snapshot: CallSnapshot) -> NextAction:
    """What the agent should do next, given only the persisted state."""
    if snapshot.intent is Intent.UNKNOWN:
        return NextAction(ActionKind.ASK_INTENT)

    for slot in (SlotKind.PICKUP, SlotKind.DESTINATION):
        value = getattr(snapshot, slot.value)
        if not value.raw:
            return NextAction(_ASK_FOR_SLOT[slot], slot)
        if value.selected is None:
            if len(value.candidates) > 1:
                return NextAction(ActionKind.DISAMBIGUATE, slot)
            return NextAction(_ASK_FOR_SLOT[slot], slot)
        if not value.confirmed:
            return NextAction(ActionKind.CONFIRM, slot)

    if not snapshot.vehicle_id:
        return NextAction(ActionKind.ASK_VEHICLE)
    # Only a ride needs a pickup time. Someone who asked what a route costs is
    # owed the price, not a question about when they are leaving.
    if snapshot.schedule is None and snapshot.intent is Intent.BOOK_RIDE:
        return NextAction(ActionKind.ASK_SCHEDULE)
    return NextAction(ActionKind.READY)


#: Administrative prefixes, so "Hoàn Kiếm" and "Quận Hoàn Kiếm" compare equal
#: when deciding whether the read-back already said it.
_AREA_PREFIX = re.compile(r"^(?:quan|huyen|thi xa|thanh pho|tinh|phuong|xa)\s+")


def _already_said(spoken: str, part: str) -> bool:
    """Whether ``part`` is already the tail of what has been said.

    Anchored at the end rather than searched anywhere, because a place can carry
    a city inside its own name: "Ga Hà Nội, 120 Lê Duẩn" has not said which city
    it is in, and dropping "Hà Nội" from that read-back would lose real
    information.
    """
    target = _AREA_PREFIX.sub("", normalize_query(part))
    if not target:
        return True
    tail = [_AREA_PREFIX.sub("", normalize_query(segment)) for segment in spoken.split(",")]
    return target in tail[-2:]


def read_back(slot: SlotKind, candidate: AddressCandidate) -> str:
    """Spoken read-back used to obtain explicit confirmation.

    The district and the city are appended only when the address has not
    already ended with them. A geocoder that returns a whole formatted address
    — Goong puts ``formatted_address`` straight into ``display_address`` and
    then reports the city separately — would otherwise have the agent say
    "…, Hoàn Kiếm, Hà Nội, Hà Nội", and a read-back that stutters is one the
    customer has to parse twice before they can agree to it.
    """
    label = "Điểm đón" if slot is SlotKind.PICKUP else "Điểm đến"
    spoken = candidate.display_address
    for part in (candidate.district, candidate.city):
        if part and not _already_said(spoken, part):
            spoken = f"{spoken}, {part}"
    return f"{label} là {spoken}. Thông tin này đã đúng chưa ạ?"


_INTENT_TEXT: dict[Intent, str] = {
    Intent.BOOK_RIDE: "Khách muốn đặt xe",
    Intent.FARE_ESTIMATE: "Khách hỏi giá cước",
    Intent.TRIP_STATUS: "Khách tra cứu chuyến đi",
    Intent.UNKNOWN: "Chưa xác định được yêu cầu của khách",
}


def summarize_for_operator(snapshot: CallSnapshot) -> str:
    """Short Vietnamese context summary attached to every handoff."""
    lines = [_INTENT_TEXT[snapshot.intent] + "."]

    for slot, label in ((SlotKind.PICKUP, "Điểm đón"), (SlotKind.DESTINATION, "Điểm đến")):
        value = getattr(snapshot, slot.value)
        if value.confirmed and value.selected:
            lines.append(f"{label}: {value.selected.display_address} (đã xác nhận).")
        elif value.selected:
            lines.append(f"{label}: {value.selected.display_address} (chưa xác nhận).")
        elif len(value.candidates) > 1:
            options = " / ".join(c.display_address for c in value.candidates)
            lines.append(f'{label}: khách nói "{value.raw}" — còn mơ hồ giữa {options}.')
        elif value.raw:
            lines.append(f'{label}: khách nói "{value.raw}" — chưa tìm được địa chỉ khớp.')
        else:
            lines.append(f"{label}: chưa có thông tin.")

    # A scheduled pickup is the first thing the operator needs: a ride for
    # 20:00 is a different job from one they are dispatching right now.
    if snapshot.schedule is not None and snapshot.schedule.kind is ScheduleKind.LATER:
        lines.append(f"Khách hẹn đón lúc {snapshot.schedule.display}.")

    if snapshot.recognition_failures > 0:
        lines.append(f"Nghe không rõ {snapshot.recognition_failures} lần.")
    if snapshot.last_error:
        lines.append(f"Lỗi hệ thống: {snapshot.last_error}")
    return " ".join(lines)
