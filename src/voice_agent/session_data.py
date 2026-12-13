"""Typed per-call business state for the LiveKit-native AloSM agent."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from src.core.domain.draft import BookingDraft
from src.core.domain.failure import HandoffState, VoiceFailure
from src.core.domain.places import PlaceCandidate
from src.core.domain.quote import BookingResult, QuoteSnapshot
from src.core.domain.support import PostBookingSupportState, post_booking_menu_message
from src.core.domain.types import (
    BookingField,
    BookingSlotStatus,
    BookingTarget,
    ConfirmationStatus,
    FailureCode,
    FallbackAction,
    PostBookingStage,
    SessionLifecycle,
    VehicleType,
)
from src.core.domain.vehicle import (
    _VEHICLE_OPTION_DETAILS,
    _VEHICLE_SPOKEN_LABELS,
    VEHICLE_TYPE_ORDER,
    vehicle_spoken_label,
)


class AloSMSessionData(BaseModel):
    """Business userdata owned by one LiveKit ``AgentSession``."""

    model_config = ConfigDict(extra="forbid")

    app_session_id: str
    call_id: str
    user_id: str
    participant_identity: str
    consent_granted: bool = True
    recording_enabled: bool = False
    booking_draft: BookingDraft = Field(default_factory=BookingDraft)
    last_asr_confidence: float | None = None
    handoff_requested: bool = False
    critical_confidence_threshold: float = Field(default=0.65, ge=0, le=1)
    persistence_revision: int = Field(default=0, ge=0)
    persistence_enabled: bool = True
    recovered: bool = False
    last_failure: VoiceFailure | None = None
    handoff: HandoffState | None = None
    lifecycle_status: SessionLifecycle = "active"
    post_booking_support: PostBookingSupportState | None = None
    #: Engine state when ``BOOKING_CORE`` is shadow/core; None under ``legacy``.
    core_state: dict[str, object] | None = None

    _core_republisher: Callable[[], Awaitable[None]] | None = PrivateAttr(default=None)
    _transcript_rewrite_lock: asyncio.Lock = PrivateAttr(default_factory=asyncio.Lock)
    _transcript_rewrite_tasks: dict[str, asyncio.Task[object]] = PrivateAttr(default_factory=dict)

    @property
    def transcript_rewrite_lock(self) -> asyncio.Lock:
        """Coordinate rewrite task creation and finalized-message updates."""

        return self._transcript_rewrite_lock

    @property
    def transcript_rewrite_tasks(self) -> dict[str, asyncio.Task[object]]:
        """Return the per-item rewrite barriers owned by this call session."""

        return self._transcript_rewrite_tasks

    def remember_transcript_rewrite_task(
        self,
        item_id: str,
        task: asyncio.Task[object],
        *,
        limit: int = 128,
    ) -> None:
        """Retain a bounded barrier so duplicate hooks join one rewrite result."""

        self._transcript_rewrite_tasks[item_id] = task
        while len(self._transcript_rewrite_tasks) > max(limit, 1):
            self._transcript_rewrite_tasks.pop(next(iter(self._transcript_rewrite_tasks)))

    def durable_state(self) -> dict[str, object]:
        """Return only resumable business state; never transcript or raw audio."""

        return {
            "schema_version": "1",
            "booking_draft": self.booking_draft.model_dump(mode="json"),
            "last_failure": (self.last_failure.model_dump(mode="json") if self.last_failure else None),
            "handoff": self.handoff.model_dump(mode="json") if self.handoff else None,
            "lifecycle_status": self.lifecycle_status,
            "post_booking_support": (
                self.post_booking_support.model_dump(mode="json") if self.post_booking_support else None
            ),
            **({"core_state": self.core_state} if self.core_state is not None else {}),
        }

    def restore(self, state: dict[str, object], revision: int) -> None:
        if state.get("schema_version") != "1":
            raise ValueError("VOICE_STATE_SCHEMA_UNSUPPORTED")
        self.booking_draft = BookingDraft.model_validate(state.get("booking_draft") or {})
        self.last_failure = VoiceFailure.model_validate(state["last_failure"]) if state.get("last_failure") else None
        self.handoff = HandoffState.model_validate(state["handoff"]) if state.get("handoff") else None
        self.handoff_requested = self.handoff is not None
        lifecycle = state.get("lifecycle_status") or "active"
        if lifecycle not in {"active", "completed", "cancelled"}:
            raise ValueError("VOICE_SESSION_LIFECYCLE_UNSUPPORTED")
        self.lifecycle_status = lifecycle
        self.post_booking_support = (
            PostBookingSupportState.model_validate(state["post_booking_support"])
            if state.get("post_booking_support") else None
        )
        core_state = state.get("core_state")
        self.core_state = dict(core_state) if isinstance(core_state, dict) else None
        self.persistence_revision = revision
        self.recovered = True

    def record_failure(
        self,
        code: FailureCode,
        message: str,
        *,
        retryable: bool = True,
        fallback_action: FallbackAction = "retry",
    ) -> None:
        self.last_failure = VoiceFailure(
            code=code,
            message=message,
            retryable=retryable,
            fallback_action=fallback_action,
        )

    def set_core_republisher(self, republish: Callable[[], Awaitable[None]] | None) -> None:
        """Register the core sink's ``republish`` so non-turn events can refresh snapshot v2."""
        self._core_republisher = republish

    async def republish_core_state(self) -> None:
        if self._core_republisher is not None:
            await self._core_republisher()

    def clear_failure(self) -> None:
        self.last_failure = None

    def public_state(self) -> dict[str, object]:
        return {
            **self.booking_draft.public_state(),
            "failure": self.last_failure.model_dump(mode="json") if self.last_failure else None,
            "handoff": self.handoff.model_dump(mode="json") if self.handoff else None,
            "recovered": self.recovered,
            "post_booking_support": (
                self.post_booking_support.model_dump(mode="json") if self.post_booking_support else None
            ),
        }


__all__ = [
    "AloSMSessionData",
    "BookingDraft",
    "BookingField",
    "BookingResult",
    "BookingSlotStatus",
    "BookingTarget",
    "ConfirmationStatus",
    "FailureCode",
    "FallbackAction",
    "HandoffState",
    "PlaceCandidate",
    "PostBookingStage",
    "PostBookingSupportState",
    "QuoteSnapshot",
    "SessionLifecycle",
    "VEHICLE_TYPE_ORDER",
    "VehicleType",
    "VoiceFailure",
    "_VEHICLE_OPTION_DETAILS",
    "_VEHICLE_SPOKEN_LABELS",
    "post_booking_menu_message",
    "vehicle_spoken_label",
]
