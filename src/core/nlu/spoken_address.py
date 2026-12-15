"""Turns a *spoken* address into the written one a geocoder understands.

A customer says "số mười hai xẹt ba ngõ bốn mươi lăm Nguyễn Trãi". The speech
recognizer writes exactly that, numbers as words and the slash as "xẹt", and a
geocoder that gets it back finds nothing: it knows ``12/3 ngõ 45``, not the way
it sounds. This module is the missing step between the two.

Only the number and the separator change. The rest of the sentence keeps its
case and its words, because the same text is still shown to the customer and to
the operator.

Why the conversion is gated by context
--------------------------------------
Vietnamese place names start with number words: Hai Bà Trưng, Ba Đình, Năm Căn,
Ba Tháng Hai. A rule that turned every "hai" into "2" would send "quận 2 Bà
Trưng" to the geocoder. So a spoken number becomes digits only where an address
puts a number:

* it is joined to another number by a separator word ("mười hai xẹt ba"), or
* it follows a word that introduces one (``số``, ``ngõ``, ``ngách``, ``hẻm`` …), or
* it follows ``quận`` / ``phường`` and the number is clearly over (end of the
  sentence, a comma, or the next word is the city or another unit).

Names that begin with a number word are listed in ``_PROTECTED_NAMES`` and are
never cut into. Add to that list when a name is converted by mistake.

Known ambiguity, chosen deliberately: after "trăm" a bare unit is read as the
tens digit ("một trăm hai" is 120), because that is how people say it. Say
"một trăm linh hai" for 102.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_UNITS: dict[str, int] = {
    "không": 0,
    "một": 1,
    "mốt": 1,
    "hai": 2,
    "ba": 3,
    "bốn": 4,
    "tư": 4,
    "năm": 5,
    "lăm": 5,
    "nhăm": 5,
    "sáu": 6,
    "bảy": 7,
    "bẩy": 7,
    "tám": 8,
    "chín": 9,
}

#: Words that give a number its size. A run holding one of these is read the way
#: Vietnamese counts ("một trăm hai mươi ba"); a run of plain digits is read one
#: digit at a time ("một hai ba").
_SCALE_WORDS = frozenset({"mười", "mươi", "chục", "trăm", "nghìn", "ngàn", "linh", "lẻ"})

_NUMBER_WORDS = frozenset(_UNITS) | _SCALE_WORDS

#: What a customer says for "/". "xẹt" and "xuyệt" are how it sounds out loud,
#: the others are the spellings a recognizer produces for them.
_SEPARATORS = frozenset({"xẹt", "xẹc", "sẹt", "sẹc", "xét", "xuyệt", "suyệt", "xuyệc", "trên", "gạch", "slash"})

#: Words after which a number is a house, lane or unit number.
_MARKERS = frozenset(
    {
        "số",
        "nhà",
        "ngõ",
        "ngách",
        "hẻm",
        "kiệt",
        "tổ",
        "khu",
        "lô",
        "km",
        "tầng",
        "phòng",
        "xóm",
        "thôn",
        "đội",
        "cụm",
    }
)

_AREA_WORDS = frozenset({"quận", "phường"})

#: What may follow "quận ba" / "phường mười hai" so that the number is known to be
#: over: another administrative word, the city, or the end of the request.
_AFTER_AREA_NUMBER = frozenset(
    {
        "quận",
        "phường",
        "thành",
        "tp",
        "tỉnh",
        "hà",
        "sài",
        "hồ",
        "hcm",
        "đà",
        "nhé",
        "nha",
        "ạ",
        "và",
        "rồi",
        "đi",
        "đến",
        "tới",
        "về",
    }
)

#: Names that begin with a number word. Matched on the words as spoken, lowercase.
_PROTECTED_NAMES: tuple[tuple[str, ...], ...] = tuple(
    tuple(name.split())
    for name in (
        "hai bà trưng",
        "ba đình",
        "ba vì",
        "ba la",
        "ba tri",
        "ba son",
        "ba tơ",
        "năm căn",
        "bảy hiền",
        "bảy núi",
        "mười tám thôn",
        "ba mươi tháng tư",
    )
)

_PUNCT = ".,;:!?\"'()"
_DIGIT_TOKEN = re.compile(r"\d+(?:/\d+)*[A-Za-z]?")
_SPACED_SLASH = re.compile(r"(?<=\d)\s*/\s*(?=\d)")


@dataclass(frozen=True, slots=True)
class _Tok:
    text: str
    lead: str
    core: str
    trail: str

    @property
    def key(self) -> str:
        return self.core.casefold()


def _tokenize(text: str) -> list[_Tok]:
    tokens: list[_Tok] = []
    for chunk in text.split():
        stripped_lead = chunk.lstrip(_PUNCT)
        lead = chunk[: len(chunk) - len(stripped_lead)]
        core = stripped_lead.rstrip(_PUNCT)
        trail = stripped_lead[len(core) :]
        tokens.append(_Tok(chunk, lead, core, trail))
    return tokens


def _below_100(words: list[str]) -> int | None:
    first = words[0]
    if first == "mười":
        if len(words) == 1:
            return 10
        if len(words) == 2 and words[1] in _UNITS and _UNITS[words[1]] > 0:
            return 10 + _UNITS[words[1]]
        return None
    if first in _UNITS and len(words) >= 2 and words[1] in ("mươi", "chục"):
        tens = _UNITS[first]
        if tens == 0 or (words[1] == "mươi" and tens < 2):
            return None
        if len(words) == 2:
            return tens * 10
        if len(words) == 3 and words[2] in _UNITS and _UNITS[words[2]] > 0:
            return tens * 10 + _UNITS[words[2]]
        return None
    if len(words) == 1 and first in _UNITS:
        return _UNITS[first]
    return None


def _below_1000(words: list[str]) -> int | None:
    if not words:
        return None
    if len(words) >= 2 and words[0] in _UNITS and words[1] == "trăm" and _UNITS[words[0]] > 0:
        hundreds = _UNITS[words[0]] * 100
        rest = words[2:]
        if not rest:
            return hundreds
        if rest[0] in ("linh", "lẻ"):
            if len(rest) == 2 and rest[1] in _UNITS:
                return hundreds + _UNITS[rest[1]]
            return None
        if len(rest) == 1 and rest[0] in _UNITS and _UNITS[rest[0]] > 0:
            # "một trăm hai" is 120: the "mươi" is left out when speaking.
            return hundreds + _UNITS[rest[0]] * 10
        tail = _below_100(rest)
        return None if tail is None else hundreds + tail
    return _below_100(words)


def _read_scaled(words: list[str]) -> int | None:
    for thousand in ("nghìn", "ngàn"):
        if thousand in words:
            if words.count(thousand) != 1:
                return None
            at = words.index(thousand)
            left, right = words[:at], words[at + 1 :]
            head = _below_1000(left)
            if head is None:
                return None
            if not right:
                return head * 1000
            if len(right) == 1 and right[0] in _UNITS:
                return None  # "một nghìn hai": 1,200 or 1,002? Leave it for the customer to clarify.
            tail = _below_1000(right)
            return None if tail is None else head * 1000 + tail
    return _below_1000(words)


def _read_number(words: list[str]) -> str | None:
    """The digits for a run of number words, or ``None`` when it is not a number."""

    if not words or words[0] == "không":
        return None
    if any(word in _SCALE_WORDS for word in words):
        value = _read_scaled(words)
        return None if value is None else str(value)
    if all(word in _UNITS for word in words):
        return "".join(str(_UNITS[word]) for word in words)
    return None


def _protected_cut(tokens: list[_Tok], start: int, length: int) -> int:
    """How many of the ``length`` number words from ``start`` may be converted.

    A name such as "Hai Bà Trưng" starts with a number word that is not a number;
    the run is cut just before it, so "số năm Hai Bà Trưng" still reads "số 5 …".
    """

    for offset in range(length):
        at = start + offset
        for name in _PROTECTED_NAMES:
            window = tokens[at : at + len(name)]
            if len(window) == len(name) and all(tok.key == word for tok, word in zip(window, name, strict=True)):
                return offset
    return length


@dataclass(frozen=True, slots=True)
class _Element:
    """One number in a chain, with the tokens it used."""

    digits: str
    end: int
    spoken: bool
    trail: str


def _element(tokens: list[_Tok], at: int) -> _Element | None:
    if at >= len(tokens):
        return None
    token = tokens[at]
    if _DIGIT_TOKEN.fullmatch(token.core):
        return _Element(token.core, at + 1, False, token.trail)

    end = at
    while end < len(tokens) and tokens[end].key in _NUMBER_WORDS:
        end += 1
        if tokens[end - 1].trail:
            break
    length = _protected_cut(tokens, at, end - at)
    end = at + length
    if end == at:
        return None
    # "ba tháng hai", "hai mươi tháng chín": a date or a street named for one.
    if end < len(tokens) and tokens[end].key == "tháng" and not tokens[end - 1].trail:
        return None
    digits = _read_number([tok.key for tok in tokens[at:end]])
    if digits is None:
        return None
    return _Element(digits, end, True, tokens[end - 1].trail)


def _separator_width(tokens: list[_Tok], at: int) -> int:
    if at >= len(tokens) or tokens[at].trail or tokens[at].key not in _SEPARATORS:
        return 0
    if tokens[at].key == "gạch" and at + 1 < len(tokens) and tokens[at + 1].key == "chéo":
        return 2
    return 1


def _area_number_is_over(tokens: list[_Tok], element: _Element) -> bool:
    if element.trail or element.end >= len(tokens):
        return True
    return tokens[element.end].key in _AFTER_AREA_NUMBER


def normalize_spoken_address(text: str) -> str:
    """Written form of a spoken address; the input unchanged when nothing applies."""

    if not text:
        return text
    tokens = _tokenize(_SPACED_SLASH.sub("/", text))
    out: list[str] = []
    at = 0
    previous = ""
    while at < len(tokens):
        first = _element(tokens, at)
        if first is None:
            out.append(tokens[at].text)
            previous = tokens[at].key
            at += 1
            continue

        parts = [first.digits]
        end, last = first.end, first
        while not last.trail:
            width = _separator_width(tokens, end)
            following = _element(tokens, end + width) if width else None
            if following is None:
                break
            parts.append(following.digits)
            end, last = following.end, following

        joined = len(parts) > 1
        converts = joined or (
            first.spoken and (previous in _MARKERS or (previous in _AREA_WORDS and _area_number_is_over(tokens, first)))
        )
        if not converts:
            # Left exactly as it was said, one word at a time, so a name that only
            # starts like a number is not swallowed.
            out.append(tokens[at].text)
            previous = tokens[at].key
            at += 1
            continue

        out.append(tokens[at].lead + "/".join(parts) + last.trail)
        previous = tokens[end - 1].key
        at = end
    return " ".join(out)
