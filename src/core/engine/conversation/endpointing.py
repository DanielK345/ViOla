"""Deciding when a customer has finished, not merely paused.

A recognizer segments on acoustic silence. It has no idea whether a sentence is
complete — so "cho tôi đi từ… ừm… Hồ Gươm" arrives as two or three separate
finals. Handing each one to :class:`~src.core.engine.conversation.ConversationMachine`
gives it "cho tôi đi từ" to make sense of, which produces a clarification the
customer did not need and, three of those later, a handoff caused entirely by
the system cutting them off mid-thought.

This aggregator sits between the two. A committed fragment is held briefly; if
another arrives, they are joined. The turn is released only after the customer
has genuinely stopped, or once holding it any longer would be its own rudeness.

Deliberately not here: voice activity detection, or any judgement about whether
the *meaning* is complete. Both are worth having — a semantic end-of-turn model
is what LiveKit's turn detector does — but both need a model and evidence, and
neither is needed to stop cutting sentences in half. Timing alone fixes that.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class EndpointingConfig:
    """Tuning inputs. Environment-driven (``AGENTS.md``), never hard-coded.

    The defaults are a starting point chosen to be conservative, not a measured
    optimum. ``docs/decisions/0004-turn-taking-endpointing-barge-in.md`` records
    no latency evidence for them yet.
    """

    #: Quiet time after a fragment before the turn is considered over.
    silence_seconds: float = 0.6
    #: Longer grace period when the transcript ends like an unfinished phrase.
    incomplete_silence_seconds: float = 1.1
    #: Ceiling from the first fragment. A customer who keeps talking must not be
    #: able to hold the turn open forever, or the agent never answers.
    max_hold_seconds: float = 2.5

    def __post_init__(self) -> None:
        if self.silence_seconds <= 0:
            raise ValueError("silence_seconds phải lớn hơn 0.")
        if self.incomplete_silence_seconds < self.silence_seconds:
            raise ValueError("incomplete_silence_seconds must be >= silence_seconds")
        if self.max_hold_seconds < self.silence_seconds:
            raise ValueError("max_hold_seconds phải lớn hơn hoặc bằng silence_seconds.")


@dataclass(slots=True)
class _Pending:
    fragments: list[str]
    confidences: list[float]
    #: Monotonic seconds. First fragment, for the ceiling.
    opened_at: float
    #: Monotonic seconds. Most recent fragment, for the silence window.
    touched_at: float


@dataclass(frozen=True, slots=True)
class Turn:
    text: str
    #: Mean of the scores that came with the fragments, or ``None`` when no
    #: recognizer supplied any. A missing score stays missing: ADR 0002 refuses
    #: to invent one, and averaging nothing into ``0.0`` would trip the
    #: low-confidence guard on every provider that reports no score.
    confidence: float | None
    #: How many recognizer finals were joined. 1 means the recognizer and the
    #: customer agreed about where the sentence ended.
    fragments: int
    #: When the customer actually stopped, on the caller's clock — the last
    #: fragment, not the moment the hold expired. Response time is measured from
    #: here; measuring from the release would quietly subtract the whole
    #: endpointing window from the number the PRD sets a target for.
    ended_at: float
    #: Lượt này đã bị giữ theo nhánh «câu chưa trọn ý» (1,1 s) thay vì nhánh
    #: thường (0,6 s).
    #:
    #: Có mặt ở đây vì nó là **quyết định sản phẩm cần đo trước khi chỉnh**:
    #: chênh lệch hai ngưỡng là nửa giây trên một ngân sách 2,5 giây, và không
    #: ai biết nhánh dài fires bao nhiêu phần trăm lượt nói thật. Người gọi ghi
    #: lại con số; module này chỉ nói ra nó đã chọn nhánh nào.
    held_as_incomplete: bool = False


@dataclass(slots=True)
class TurnAggregator:
    """Joins recognizer fragments into one customer turn.

    Time is passed in rather than read, so the tests are about behaviour and not
    about sleeping.
    """

    config: EndpointingConfig = field(default_factory=EndpointingConfig)
    _pending: _Pending | None = field(default=None, init=False)

    @property
    def waiting(self) -> bool:
        return self._pending is not None

    def offer(self, text: str, *, confidence: float | None, now: float) -> None:
        """Take one recognizer final. Never releases a turn by itself."""
        fragment = text.strip()
        if not fragment:
            # Whitespace is not the customer speaking, and letting it restart
            # the silence window would delay the real turn behind it.
            return
        if self._pending is None:
            self._pending = _Pending(
                fragments=[fragment],
                confidences=[confidence] if confidence is not None else [],
                opened_at=now,
                touched_at=now,
            )
            return
        self._pending.fragments.append(fragment)
        if confidence is not None:
            self._pending.confidences.append(confidence)
        self._pending.touched_at = now

    def due_at(self) -> float | None:
        """When the held turn should be released, or ``None`` if none is held.

        The earlier of "they have stopped" and "we have waited long enough".
        """
        pending = self._pending
        if pending is None:
            return None
        text = " ".join(pending.fragments)
        silence = self.config.incomplete_silence_seconds if _looks_incomplete(text) else self.config.silence_seconds
        return min(
            pending.touched_at + silence,
            pending.opened_at + self.config.max_hold_seconds,
        )

    def take(self, now: float) -> Turn | None:
        """The finished turn if it is due, otherwise ``None``."""
        due = self.due_at()
        if due is None or now < due:
            return None
        return self.flush()

    def flush(self) -> Turn | None:
        """Release whatever is held, due or not.

        Used when waiting is no longer meaningful — the recognition stream ended,
        or the call is closing. A fragment already spoken is still a fragment the
        customer said, so it is delivered rather than discarded.
        """
        pending, self._pending = self._pending, None
        if pending is None:
            return None
        text = " ".join(pending.fragments)
        return Turn(
            text=text,
            confidence=(sum(pending.confidences) / len(pending.confidences) if pending.confidences else None),
            fragments=len(pending.fragments),
            ended_at=pending.touched_at,
            held_as_incomplete=_looks_incomplete(text),
        )

    def discard(self) -> None:
        """Drop the held turn.

        For the case where the customer's own words have been overtaken — they
        pressed a button, or an operator took the call — and answering the
        half-sentence would be answering a question nobody is asking any more.
        """
        self._pending = None


_INCOMPLETE_ENDINGS = (
    " từ",
    " tu",
    " đến",
    " den",
    " ở",
    " o",
    " tại",
    " lúc",
    " vào",
    " và",
    " với",
    " cho",
    " muốn",
)


def _looks_incomplete(text: str) -> bool:
    """Conservative Vietnamese phrase-boundary hint, not semantic inference."""
    normalized = f" {text.strip().lower()}"
    return normalized.endswith(_INCOMPLETE_ENDINGS) or normalized.endswith((",", ":", "-"))
