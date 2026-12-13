"""The geocoding corpus, its scoring rules and the runner's refusal to measure without keys."""

from __future__ import annotations

import sys

import pytest

from benchmarks.geocoding.scoring import (
    GeoCase,
    evaluate,
    load_cases,
    normalize_text,
    run_corpus,
    semantic_name_match,
    summarize,
    target_rank,
)
from scripts import eval_geocoding


def test_the_corpus_is_large_labelled_and_covers_the_hard_cases() -> None:
    cases = load_cases()
    assert len(cases) >= 100
    assert len({c.id for c in cases}) == len(cases)
    behaviors = {c.expected_behavior for c in cases}
    assert {"single_target", "clarify", "no_match", "outside_scope"} <= behaviors
    assert {"poi", "full_address", "colloquial", "typo", "missing_context"} <= {c.category for c in cases}
    assert all(c.canonical_target for c in cases if c.expected_behavior == "single_target")
    assert any(c.must_not_auto_select for c in cases)


@pytest.mark.parametrize(
    ("expected", "candidate", "match"),
    [
        ("Hồ Hoàn Kiếm", "Hồ Hoàn Kiếm, Hàng Trống, Hoàn Kiếm, Hà Nội", True),
        ("Ho Hoan Kiem", "hồ hoàn kiếm", True),  # diacritics and case are not the provider's fault
        ("Hồ Tây", "Hồ Hoàn Kiếm, Hà Nội", False),
        ("Hà Nội", "91 Trung Kính, Yên Hòa, Cầu Giấy, Hà Nội", True),  # containment, by design
        ("Chợ", "Chợ Đồng Xuân, Hà Nội", True),
        ("Công viên Thống Nhất Hà Nội", "Thống Nhất Công viên, Hai Bà Trưng, Hà Nội", True),  # same tokens, new order
        ("Văn Miếu Quốc Tử Giám", "Quốc Tử Giám, Đống Đa, Hà Nội", False),  # 60% overlap is below the 80% bar
        ("", "anything", False),
    ],
)
def test_semantic_matching_is_conservative_but_diacritic_blind(expected: str, candidate: str, match: bool) -> None:
    assert semantic_name_match(expected, candidate) is match


def test_a_one_word_target_matches_only_by_containment() -> None:
    assert semantic_name_match("Bách", "Khoa Bách Hà Nội đại học")  # contained as a substring
    assert not semantic_name_match("Bách", "Hồ Tây, Hà Nội")  # one token never matches by overlap
    assert normalize_text("Đường Láng") == "duong lang"


def _case(**overrides: object) -> GeoCase:
    base = {
        "id": "T1",
        "query": "q",
        "category": "poi",
        "expected_behavior": "single_target",
        "canonical_target": "Hồ Hoàn Kiếm",
        "accepted_aliases": ("Hồ Gươm",),
        "must_not_auto_select": False,
    }
    return GeoCase(**{**base, **overrides})  # type: ignore[arg-type]


def test_rank_uses_aliases_and_position() -> None:
    case = _case()
    assert target_rank(case, ["Ga Hà Nội", "Hồ Gươm, Hà Nội"]) == 2
    assert target_rank(case, ["Ga Hà Nội"]) is None
    assert target_rank(_case(canonical_target=None), ["Hồ Gươm"]) is None


async def test_the_summary_separates_misses_from_outages_and_checks_safe_selection() -> None:
    cases = [
        _case(id="hit"),
        _case(id="late"),
        _case(id="miss"),
        _case(id="down"),
        _case(id="ambiguous", expected_behavior="clarify", canonical_target=None, must_not_auto_select=True),
        _case(id="auto", expected_behavior="clarify", canonical_target=None, must_not_auto_select=True),
        _case(id="nothing", expected_behavior="no_match", canonical_target=None),
    ]
    answers = {
        "hit": ["Hồ Hoàn Kiếm, Hà Nội"],
        "late": ["Ga Hà Nội", "Hồ Gươm"],
        "miss": ["Ga Hà Nội"],
        "ambiguous": ["A", "B"],
        "auto": ["A"],  # exactly one candidate would be selected for the customer
        "nothing": [],
    }
    ids = iter(case.id for case in cases)
    current: list[str] = []

    async def search(query: str) -> list[str]:
        case_id = next(ids)
        current.append(case_id)
        if case_id == "down":
            raise TimeoutError("provider down")
        return answers[case_id]

    ticks = iter(range(0, 1000, 5))
    results = await run_corpus(search, cases, clock=lambda: next(ticks) / 1000)
    summary = summarize(results)

    assert summary["errors"] == 1
    single = summary["single_target"]
    assert single["n"] == 3  # the outage is excluded, not counted as a miss
    assert single["top1"] == pytest.approx(1 / 3, abs=1e-4)
    assert single["recall_at_3"] == pytest.approx(2 / 3, abs=1e-4)
    assert summary["safe_selection"] == {"n": 2, "rate": 0.5}
    assert summary["no_match_returns_nothing"] == {"n": 1, "rate": 1.0}
    assert summary["latency_ms"]["p50"] == 5.0


def test_an_error_result_has_no_rank_and_no_safe_flag() -> None:
    result = evaluate(_case(must_not_auto_select=True), [], error="TimeoutError", latency_ms=1.0)
    assert result.rank is None and result.safe is None and result.error == "TimeoutError"


def test_the_runner_refuses_to_measure_without_the_provider_keys(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("GOONG_API_KEY", "GOGODUK_API_KEY"):
        monkeypatch.setenv(name, "")
    monkeypatch.setattr(sys, "argv", ["eval_geocoding.py", "--chain", "goong,gogoduk"])

    assert eval_geocoding.main() == 2
    err = capsys.readouterr().err
    assert "EXTERNAL_BLOCKED" in err and "GOONG_API_KEY" in err and "GOGODUK_API_KEY" in err
