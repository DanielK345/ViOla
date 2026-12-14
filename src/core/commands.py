"""UI -> worker commands, carried over LiveKit RPC.

Every command ends up in the same conversation core as a spoken utterance, so
tapping a chip and saying "chọn cái thứ hai" produce the same state transition.
``contracts/alosm.commands.v1.schema.json`` is generated from these models.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from src.core.domain.types import VehicleType

SlotName = Literal["pickup", "dropoff"]


class _Command(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TextInput(_Command):
    """Typed text replaces speech when the mic is blocked or the room is noisy."""

    method: Literal["text.input"] = "text.input"
    text: str = Field(min_length=1, max_length=500)


class TtsCancel(_Command):
    method: Literal["tts.cancel"] = "tts.cancel"


class SlotChoose(_Command):
    method: Literal["slot.choose"] = "slot.choose"
    slot: SlotName
    place_id: str = Field(min_length=1)


class SlotConfirm(_Command):
    method: Literal["slot.confirm"] = "slot.confirm"
    slot: SlotName


class SlotReject(_Command):
    method: Literal["slot.reject"] = "slot.reject"
    slot: SlotName


class VehicleChoose(_Command):
    method: Literal["vehicle.choose"] = "vehicle.choose"
    vehicle_type: VehicleType


class ScheduleChoose(_Command):
    method: Literal["schedule.choose"] = "schedule.choose"
    kind: Literal["now", "scheduled"]
    pickup_at: str | None = None  # ISO-8601 with UTC offset, required for "scheduled"


class BookingConfirm(_Command):
    """The fingerprint binds the confirmation to the quote the customer saw."""

    method: Literal["booking.confirm"] = "booking.confirm"
    quote_fingerprint: str = Field(min_length=1)


class HandoffRequest(_Command):
    method: Literal["handoff.request"] = "handoff.request"
    reason: str | None = Field(default=None, max_length=240)


class HandoffAcceptOffer(_Command):
    """"Chuyển": yes to the agent's suggestion of an operator."""

    method: Literal["handoff.accept_offer"] = "handoff.accept_offer"


class HandoffDeclineOffer(_Command):
    """"Thử lại": no to the suggestion; the agent carries on where it was."""

    method: Literal["handoff.decline_offer"] = "handoff.decline_offer"


class HandoffCancel(_Command):
    """"Quay lại trợ lý": give up waiting for an operator who has not taken the call yet."""

    method: Literal["handoff.cancel"] = "handoff.cancel"


class SessionEnd(_Command):
    method: Literal["session.end"] = "session.end"


Command = Annotated[
    TextInput
    | TtsCancel
    | SlotChoose
    | SlotConfirm
    | SlotReject
    | VehicleChoose
    | ScheduleChoose
    | BookingConfirm
    | HandoffRequest
    | HandoffAcceptOffer
    | HandoffDeclineOffer
    | HandoffCancel
    | SessionEnd,
    Field(discriminator="method"),
]
COMMAND_ADAPTER: TypeAdapter[Command] = TypeAdapter(Command)
COMMAND_METHODS: tuple[str, ...] = (
    "text.input",
    "tts.cancel",
    "slot.choose",
    "slot.confirm",
    "slot.reject",
    "vehicle.choose",
    "schedule.choose",
    "booking.confirm",
    "handoff.request",
    "handoff.accept_offer",
    "handoff.decline_offer",
    "handoff.cancel",
    "session.end",
)


def parse_command(method: str, payload: str | dict[str, object] | None) -> Command:
    """Validate an RPC call. The RPC method name is authoritative over the payload."""

    data: dict[str, object] = {}
    if isinstance(payload, str):
        data = json.loads(payload) if payload.strip() else {}
    elif payload:
        data = dict(payload)
    data["method"] = method
    return COMMAND_ADAPTER.validate_python(data)
