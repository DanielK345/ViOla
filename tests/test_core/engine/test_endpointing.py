"""Joining recognizer fragments into one customer turn.

The bug this exists to prevent: a customer hesitates, the recognizer commits
"cho tôi đi từ", and the machine answers a half-sentence. Three of those and the
customer is handed to a human because the *system* cut them off.

Time is a parameter here, never a sleep — these are assertions about the rule,
not about the clock.
"""

from __future__ import annotations

import pytest

from src.core.engine.conversation import EndpointingConfig, TurnAggregator

CONFIG = EndpointingConfig(silence_seconds=0.6, max_hold_seconds=2.5)


def aggregator() -> TurnAggregator:
    return TurnAggregator(config=CONFIG)


class TestHolding:
    def test_a_fragment_is_not_a_turn_yet(self) -> None:
        turns = aggregator()
        turns.offer("cho tôi đi từ", confidence=0.9, now=0.0)
        assert turns.take(0.0) is None
        assert turns.waiting

    def test_a_turn_is_released_once_the_customer_has_stopped(self) -> None:
        turns = aggregator()
        turns.offer("tôi muốn đặt xe", confidence=0.9, now=0.0)
        assert turns.take(0.59) is None
        turn = turns.take(0.6)
        assert turn is not None
        assert turn.text == "tôi muốn đặt xe"
        assert turn.fragments == 1

    def test_hesitation_becomes_one_turn_not_three(self) -> None:
        turns = aggregator()
        turns.offer("cho tôi đi từ", confidence=0.9, now=0.0)
        turns.offer("ừm", confidence=0.5, now=0.3)
        turns.offer("Hồ Gươm", confidence=0.95, now=0.7)

        # Each fragment restarts the silence window, so nothing is released
        # while the customer is still going.
        assert turns.take(1.0) is None
        turn = turns.take(1.3)
        assert turn is not None
        assert turn.text == "cho tôi đi từ ừm Hồ Gươm"
        assert turn.fragments == 3

    def test_a_new_turn_starts_clean_after_one_is_taken(self) -> None:
        turns = aggregator()
        turns.offer("một", confidence=None, now=0.0)
        assert turns.take(0.6) is not None
        assert not turns.waiting

        turns.offer("hai", confidence=None, now=1.0)
        turn = turns.take(1.6)
        assert turn is not None
        assert turn.text == "hai"

    def test_an_unfinished_phrase_gets_more_time(self) -> None:
        turns = aggregator()
        turns.offer("don toi o", confidence=None, now=0.0)
        assert turns.take(0.6) is None
        assert turns.take(1.09) is None
        assert turns.take(1.1) is not None

    def test_a_complete_phrase_keeps_the_fast_window(self) -> None:
        turns = aggregator()
        turns.offer("Ho Guom", confidence=None, now=0.0)
        assert turns.take(0.6) is not None


class TestCeiling:
    def test_a_customer_who_never_pauses_still_gets_an_answer(self) -> None:
        turns = aggregator()
        # A fragment every 0.4s: the silence window never elapses on its own,
        # so only the ceiling can end this turn.
        for step in range(7):
            moment = step * 0.4
            turns.offer(f"phần {step}", confidence=0.9, now=moment)
            assert turns.take(moment) is None

        # 2.5s after the first fragment, the ceiling releases it mid-flow.
        assert turns.take(2.4) is None
        turn = turns.take(2.5)
        assert turn is not None
        assert turn.fragments == 7

    def test_the_ceiling_is_measured_from_the_first_fragment(self) -> None:
        turns = aggregator()
        turns.offer("bắt đầu", confidence=None, now=10.0)
        turns.offer("tiếp", confidence=None, now=10.4)
        assert turns.due_at() == pytest.approx(11.0)


class TestConfidence:
    def test_scores_are_averaged_across_the_fragments(self) -> None:
        turns = aggregator()
        turns.offer("một", confidence=0.6, now=0.0)
        turns.offer("hai", confidence=0.8, now=0.2)
        turn = turns.take(0.8)
        assert turn is not None
        assert turn.confidence == pytest.approx(0.7)

    def test_no_score_stays_no_score(self) -> None:
        """Averaging nothing into 0.0 would trip the low-confidence guard."""
        turns = aggregator()
        turns.offer("một", confidence=None, now=0.0)
        turns.offer("hai", confidence=None, now=0.2)
        turn = turns.take(0.8)
        assert turn is not None
        assert turn.confidence is None

    def test_a_scored_fragment_among_unscored_ones_still_counts(self) -> None:
        turns = aggregator()
        turns.offer("một", confidence=None, now=0.0)
        turns.offer("hai", confidence=0.4, now=0.2)
        turn = turns.take(0.8)
        assert turn is not None
        assert turn.confidence == pytest.approx(0.4)


class TestEdges:
    def test_blank_recognition_does_not_hold_the_turn(self) -> None:
        turns = aggregator()
        turns.offer("   ", confidence=0.9, now=0.0)
        assert not turns.waiting
        assert turns.due_at() is None

    def test_blank_recognition_does_not_extend_a_real_turn(self) -> None:
        turns = aggregator()
        turns.offer("Hồ Gươm", confidence=0.9, now=0.0)
        turns.offer("  ", confidence=0.9, now=0.5)
        # Still due 0.6s after the real fragment, not after the blank one.
        assert turns.due_at() == pytest.approx(0.6)

    def test_flush_delivers_a_turn_that_is_not_due_yet(self) -> None:
        """A call ending mid-sentence still said something."""
        turns = aggregator()
        turns.offer("Hồ Gươm", confidence=0.9, now=0.0)
        turn = turns.flush()
        assert turn is not None
        assert turn.text == "Hồ Gươm"
        assert not turns.waiting

    def test_flush_on_an_empty_aggregator_is_not_an_empty_turn(self) -> None:
        assert aggregator().flush() is None

    def test_discard_drops_a_turn_nobody_is_waiting_on_any_more(self) -> None:
        turns = aggregator()
        turns.offer("Hồ Gươm", confidence=0.9, now=0.0)
        turns.discard()
        assert not turns.waiting
        assert turns.take(10.0) is None


class TestConfig:
    def test_a_silence_window_must_be_positive(self) -> None:
        with pytest.raises(ValueError):
            EndpointingConfig(silence_seconds=0.0)

    def test_a_ceiling_below_the_window_would_never_join_anything(self) -> None:
        with pytest.raises(ValueError):
            EndpointingConfig(silence_seconds=1.0, max_hold_seconds=0.5)

    def test_incomplete_window_cannot_be_faster_than_normal_silence(self) -> None:
        with pytest.raises(ValueError):
            EndpointingConfig(silence_seconds=0.6, incomplete_silence_seconds=0.5)
