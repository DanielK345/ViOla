"""Result and callback types shared by BookingTask and its mixins."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Literal

from livekit.agents import llm
from pydantic import BaseModel, ConfigDict

from src.core.domain.quote import BookingResult
from src.core.domain.types import BookingField

logger = logging.getLogger("src.voice_agent.tasks.booking")


_LOW_CONFIDENCE_TRUSTED_PLACE_PROVIDERS = frozenset(
    {"local_gazetteer", "local_landmark_mock", "local_landmark_mock_exact"}
)


class BookingOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["created", "abandoned", "needs_handoff"]
    message: str
    booking: BookingResult | None = None
    reason: str | None = None


HandoffHandler = Callable[[str], Awaitable[str]]


BookingChangeToken = tuple[BookingField, int]


def requires_location_clarification(
    message: llm.ChatMessage | None,
    threshold: float,
    candidates: list[object] | None = None,
) -> bool:
    """Repeat only when low-confidence speech has no trusted location match.

    Scribe realtime can omit word logprobs and report zero confidence for an
    otherwise correct transcript. A canonical/alias gazetteer match is stronger
    evidence than that missing confidence signal; fuzzy matches remain blocked.
    """

    is_low_confidence = (
        message is not None and message.transcript_confidence is not None and message.transcript_confidence < threshold
    )
    has_trusted_candidate = any(
        getattr(candidate, "provider", None) in _LOW_CONFIDENCE_TRUSTED_PLACE_PROVIDERS
        for candidate in (candidates or [])
    )
    return is_low_confidence and not has_trusted_candidate


_PERSISTENCE_UNAVAILABLE_SPOKEN = (
    "Hiện hệ thống chưa lưu được phiên đặt xe nên chưa thể tính giá hay đặt chuyến. "
    "Mình sẽ chuyển bạn cho tổng đài viên hỗ trợ nhé."
)
