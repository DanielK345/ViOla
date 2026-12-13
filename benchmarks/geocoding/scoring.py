"""Score a geocoder against the labelled Hanoi address corpus.

Matching and metrics follow ViOla's geocoding benchmark (MIT, used with the ViOla team's
permission) so numbers are comparable with its 0.667 top-1 reference. Retrieval quality
(top-1, recall@3, recall@5) is kept separate from safe selection: a query the corpus
marks ``must_not_auto_select`` is only safe if the geocoder does not return exactly one
candidate, because the conversation engine would select a single candidate on the
customer's behalf.

A provider error is not a miss. Errors are counted on their own so an outage cannot be
mistaken for a wrong answer, or hidden inside "no result".
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

CORPUS_PATH = Path(__file__).with_name("hanoi_corpus.json")
_NON_WORD = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE = re.compile(r"\s+")


def normalize_text(text: str | None) -> str:
    if not text:
        return ""
    value = unicodedata.normalize("NFD", unicodedata.normalize("NFC", text).lower())
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn").replace("đ", "d")
    return _SPACE.sub(" ", _NON_WORD.sub(" ", value).replace("_", " ")).strip()


def semantic_name_match(expected: str, candidate: str) -> bool:
    """Conservative match: equality, containment, or >= 80% token overlap on 2+ tokens."""
    left, right = normalize_text(expected), normalize_text(candidate)
    if not left or not right:
        return False
    if left == right or left in right or right in left:
        return True
    left_tokens, right_tokens = set(left.split()), set(right.split())
    smaller = min(len(left_tokens), len(right_tokens))
    if smaller < 2:
        return False
    return len(left_tokens & right_tokens) / smaller >= 0.8


@dataclass(frozen=True)
class GeoCase:
    id: str
    query: str
    category: str
    expected_behavior: str
    canonical_target: str | None
    accepted_aliases: tuple[str, ...]
    must_not_auto_select: bool


def load_cases(path: Path = CORPUS_PATH) -> list[GeoCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        GeoCase(
            id=item["id"],
            query=item["query"],
            category=item["category"],
            expected_behavior=item["expected_behavior"],
            canonical_target=item.get("canonical_target"),
            accepted_aliases=tuple(item.get("accepted_aliases") or ()),
            must_not_auto_select=bool(item.get("must_not_auto_select")),
        )
        for item in raw["cases"]
    ]


def target_rank(case: GeoCase, displays: Sequence[str]) -> int | None:
    if case.canonical_target is None:
        return None
    accepted = [case.canonical_target, *case.accepted_aliases]
    for rank, display in enumerate(displays, start=1):
        if any(semantic_name_match(target, display) for target in accepted if target):
            return rank
    return None


@dataclass(frozen=True)
class CaseResult:
    id: str
    category: str
    expected_behavior: str
    candidate_count: int
    rank: int | None
    error: str | None
    latency_ms: float | None
    safe: bool | None  # only for must_not_auto_select cases


def evaluate(case: GeoCase, displays: Sequence[str], *, error: str | None, latency_ms: float | None) -> CaseResult:
    count = len(displays)
    return CaseResult(
        id=case.id,
        category=case.category,
        expected_behavior=case.expected_behavior,
        candidate_count=count,
        rank=target_rank(case, displays) if error is None else None,
        error=error,
        latency_ms=latency_ms,
        safe=(count != 1) if case.must_not_auto_select and error is None else None,
    )


def _rate(values: Sequence[bool]) -> float | None:
    return None if not values else round(sum(values) / len(values), 4)


def _percentile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))], 1)


def summarize(results: Sequence[CaseResult]) -> dict[str, Any]:
    single = [r for r in results if r.expected_behavior == "single_target" and r.error is None]
    no_match = [r for r in results if r.expected_behavior == "no_match" and r.error is None]
    guarded = [r.safe for r in results if r.safe is not None]
    latencies = [r.latency_ms for r in results if r.latency_ms is not None]
    by_category: dict[str, list[CaseResult]] = defaultdict(list)
    for r in single:
        by_category[r.category].append(r)
    return {
        "cases": len(results),
        "errors": sum(1 for r in results if r.error),
        "single_target": {
            "n": len(single),
            "top1": _rate([r.rank == 1 for r in single]),
            "recall_at_3": _rate([r.rank is not None and r.rank <= 3 for r in single]),
            "recall_at_5": _rate([r.rank is not None and r.rank <= 5 for r in single]),
            "by_category_top1": {c: _rate([r.rank == 1 for r in rs]) for c, rs in sorted(by_category.items())},
        },
        "safe_selection": {"n": len(guarded), "rate": _rate([bool(g) for g in guarded])},
        "no_match_returns_nothing": {"n": len(no_match), "rate": _rate([r.candidate_count == 0 for r in no_match])},
        "latency_ms": {"p50": _percentile(latencies, 0.5), "p95": _percentile(latencies, 0.95)},
    }


async def run_corpus(
    search: Callable[[str], Awaitable[Sequence[str]]],
    cases: Sequence[GeoCase],
    *,
    clock: Callable[[], float],
) -> list[CaseResult]:
    """``search`` maps a query to the display addresses of its candidates, in rank order."""
    results: list[CaseResult] = []
    for case in cases:
        started = clock()
        try:
            displays = list(await search(case.query))
            error = None
        except Exception as exc:  # noqa: BLE001 - any provider failure is an outage, not a miss
            displays, error = [], type(exc).__name__
        results.append(evaluate(case, displays, error=error, latency_ms=(clock() - started) * 1000))
    return results


def to_json(results: Sequence[CaseResult]) -> dict[str, Any]:
    return {"summary": summarize(results), "cases": [asdict(r) for r in results]}
