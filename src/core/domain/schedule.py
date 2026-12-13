"""Pickup time the customer asked for, resolved on the server."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator


class RideSchedule(BaseModel):
    """Either "pick me up now" or a concrete, timezone-aware pickup instant."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["now", "scheduled"] = "now"
    pickup_at: str | None = None  # ISO-8601 with UTC offset; only for kind="scheduled"
    timezone: str = "Asia/Ho_Chi_Minh"
    raw: str | None = None  # what the customer said, kept for audit and read-back

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if self.kind == "now":
            if self.pickup_at is not None:
                raise ValueError("pickup_at must be empty when kind is 'now'")
            return self
        if self.pickup_at is None:
            raise ValueError("pickup_at is required when kind is 'scheduled'")
        parsed = datetime.fromisoformat(self.pickup_at)
        if parsed.tzinfo is None:
            raise ValueError("pickup_at must carry a UTC offset")
        return self
