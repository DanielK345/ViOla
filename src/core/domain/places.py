"""Place candidates offered to the customer."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class PlaceCandidate(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    place_id: str
    display_name: str
    address: str
    provider: str
    city: str | None = None
