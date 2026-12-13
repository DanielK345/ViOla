"""Shared monkeypatch helper: AloSMAgent's tool groups live in separate modules."""

import pytest

PUBLISH_MODULES = (
    "src.voice_agent.agent",
    "src.voice_agent.agent_tools.cancel",
    "src.voice_agent.agent_tools.handoff",
    "src.voice_agent.agent_tools.post_booking",
)


def patch_agent_publish(monkeypatch: pytest.MonkeyPatch, replacement: object) -> None:
    for module in PUBLISH_MODULES:
        monkeypatch.setattr(f"{module}.publish_booking_state", replacement)


BOOKING_PUBLISH_MODULES = (
    "src.voice_agent.tasks.booking",
    "src.voice_agent.tasks.booking_parts.support",
    "src.voice_agent.tasks.booking_parts.turn_handlers",
)


def patch_booking_publish(monkeypatch: pytest.MonkeyPatch, replacement: object) -> None:
    """BookingTask's method groups import publish_booking_state into separate modules."""
    for module in BOOKING_PUBLISH_MODULES:
        monkeypatch.setattr(f"{module}.publish_booking_state", replacement, raising=False)
