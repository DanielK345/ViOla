"""Failure and handoff state of a call."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from src.core.domain.types import FailureCode, FallbackAction


class VoiceFailure(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: FailureCode
    message: str
    retryable: bool = True
    fallback_action: FallbackAction = "retry"


class HandoffState(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    handoff_id: str
    status: Literal["pending", "accepted", "connected", "resolved", "failed"] = "pending"
    reason_code: str
    operator_id: str | None = None
    room_name: str | None = None
