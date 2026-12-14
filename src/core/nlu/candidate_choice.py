"""Pick one of several read-out addresses from what the customer *said*.

The machine reads "thứ nhất, Tòa A; thứ hai, Tòa B" and the customer answers
"tòa B", "cái thứ hai", "cái đầu tiên", "không phải cái đầu". Before this
module only the on-screen buttons could answer, so a voice-only caller was
asked the same question again until the failure ceiling handed them to an
operator.

The rule throughout is the one the rest of the engine follows for
booking-critical entities: when the answer is not unmistakable, do not pick.
``CandidateChoice()`` (no index, not "none of them") means *unclear* and the
caller asks again.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from src.core.engine.domain.text import normalize_query

_WORD = re.compile(r"[^\W_]+")


@dataclass(frozen=True, slots=True)
class CandidateChoice:
    """``index`` is 0-based. ``none_of_them`` means every option was refused."""

    index: int | None = None
    none_of_them: bool = False

    @property
    def clear(self) -> bool:
        return self.index is not None or self.none_of_them


UNCLEAR = CandidateChoice()


#: "không phải cái nào", "cả hai đều sai", "không đúng cái nào cả".
_NONE_OF_THEM = re.compile(
    r"\bkhong\s+(?:phai\s+|dung\s+)?(?:cai|dia chi|o|cho)?\s*nao\b"
    r"|\bca\s+(?:hai|ba|bon)\s+(?:deu\s+)?(?:khong|sai)\b"
    r"|\bkhong\s+(?:phai|dung)\s+ca\s+(?:hai|ba|bon)\b"
    r"|\bsai\s+het\b"
    r"|\bkhong\s+co\s+(?:cai|dia chi)\s+nao\b"
    r"|\bnao\s+cung\s+(?:khong|sai)\b"
)

#: Ordinals the customer can say. Kept to the first three: nobody is read more
#: options than that, and "tư"/"năm" are far more often a year or a name.
_ORDINAL = {
    "nhat": 0, "mot": 0, "1": 0, "dau": 0, "tien": 0,
    "nhi": 1, "hai": 1, "2": 1,
    "ba": 2, "3": 2,
}  # fmt: skip
#: "cái cuối", "cái sau" (the later one). Raw "sau" only — "sáu" is six.
_LAST = frozenset({"cuoi", "cung"})

#: Words that wrap an ordinal without changing it.
_WRAPPERS = frozenset(
    {
        "cai", "so", "thu", "chon", "lay", "em", "oi", "nhe", "nha", "giup", "toi", "anh", "chi",
        "thi", "di", "la", "minh", "vay", "nay", "phuong", "an", "lua", "dia", "diem", "don", "den",
    }
)  # fmt: skip

#: These only name a place when something follows them: "tòa B", "block 2".
_LABEL_WORDS = frozenset({"toa", "block", "khu", "nha", "lo", "cong", "cua", "phase", "tang"})

#: "không phải tòa B" refuses B. "Không phải, tòa B" ("no — tòa B") does not:
#: the comma makes the "không phải" a bare no, so only a refusal that runs
#: straight into what it refuses counts. Written for both spellings because
#: typed text may have no diacritics.
_NEGATION = re.compile(r"(?:chứ\s+)?kh(?:ô|o)ng\s+ph(?:ả|a)i\s+(?=[^\s,.;!?])|đâu\s+phải|dau\s+phai")
#: Matched on the raw word: "đầu" (first) folds to the same "dau" as "đâu".
_NEGATION_WORDS = frozenset({"không", "khong", "phải", "phai", "chứ", "chu", "đâu"})


def _tokens(text: str) -> list[tuple[str, str]]:
    """``(raw, plain)`` for each word, so "ạ" is never mistaken for the letter A."""
    return [(raw, normalize_query(raw)) for raw in _WORD.findall(text.casefold())]


def _label_tokens(option: str) -> set[str]:
    return {plain for _, plain in _tokens(option) if plain}


def choose_among(utterance: str, options: Sequence[str]) -> CandidateChoice:
    """Which of ``options`` the customer meant, or nothing when it is unclear."""
    count = len(options)
    if count < 2:
        return UNCLEAR
    plain = normalize_query(utterance)
    if not plain:
        return UNCLEAR
    if _NONE_OF_THEM.search(plain):
        return CandidateChoice(none_of_them=True)

    spoken = unicodedata.normalize("NFC", utterance).casefold()
    tokens = _tokens(spoken)
    negated = _NEGATION.search(spoken) is not None

    # "ạ" folds to "a"; it is a polite particle, never the letter.
    meaningful = [
        (raw, word)
        for raw, word in tokens
        if word
        and word not in _WRAPPERS
        and not (negated and raw in _NEGATION_WORDS)
        and not (word == "a" and not raw.isascii())
    ]
    if not meaningful:
        return UNCLEAR

    by_ordinal = _by_ordinal(meaningful, count)
    # A turn made only of ordinals is an ordinal answer. Anything else may name
    # the place, and then the ordinal words ("hai" in "Hai Bà Trưng") are part
    # of the name and must not be read as "the second one".
    if by_ordinal is not _NOT_ORDINAL:
        return _apply(by_ordinal, count, negated)

    hits = _by_label(meaningful, options)
    return _apply(hits, count, negated)


#: Distinguishes "turn is not an ordinal" from "ordinal, but out of range".
_NOT_ORDINAL: object = object()


def _by_ordinal(meaningful: list[tuple[str, str]], count: int) -> set[int] | object:
    indices: set[int] = set()
    for raw, word in meaningful:
        if word in _ORDINAL:
            indices.add(_ORDINAL[word])
        elif word in _LAST or (word == "sau" and raw == "sau"):
            indices.add(count - 1)
        else:
            return _NOT_ORDINAL
    return {i for i in indices if i < count}


def _by_label(meaningful: list[tuple[str, str]], options: Sequence[str]) -> set[int]:
    """Options whose *distinguishing* words the customer said.

    A word every option shares ("Keangnam", "Phạm Hùng") proves nothing, so
    only words that set one option apart from the rest count. A lone letter
    counts only when typed as a letter: "ạ" folds to "a", and "vâng ạ" must not
    pick "Tòa A".
    """
    labelled = [_label_tokens(option) for option in options]
    shared = set.intersection(*labelled)
    # A lone letter is a label only after a word that introduces one ("tòa B")
    # or when it is the whole answer. Otherwise a typed "vâng a" picks Tòa A.
    spoken: set[str] = set()
    for position, (_, word) in enumerate(meaningful):
        if len(word) > 1 or word.isdigit():
            spoken.add(word)
        elif len(meaningful) == 1 or (position > 0 and meaningful[position - 1][1] in _LABEL_WORDS):
            spoken.add(word)
    scores = []
    for label in labelled:
        distinct = label - shared
        scores.append(len(spoken & distinct))
    best = max(scores, default=0)
    if best == 0:
        return set()
    return {i for i, score in enumerate(scores) if score == best}


def _apply(indices: set[int] | object, count: int, negated: bool) -> CandidateChoice:
    chosen = indices if isinstance(indices, set) else set()
    if negated:
        # "Không phải cái đầu": with one left over, that is the answer.
        left = set(range(count)) - chosen
        return CandidateChoice(index=left.pop()) if chosen and len(left) == 1 else UNCLEAR
    return CandidateChoice(index=next(iter(chosen))) if len(chosen) == 1 else UNCLEAR
