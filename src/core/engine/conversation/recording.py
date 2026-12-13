"""A ``ConversationSink`` that only remembers what the engine would have said and done."""

from __future__ import annotations

from src.core.engine.domain import Booking, CallSnapshot, QueueEntry, TranscriptEntry


class RecordingSink:
    """Shadow mode: remember what the engine would have done, do none of it."""

    def __init__(self) -> None:
        self.snapshot: CallSnapshot | None = None
        self.spoken: list[str] = []
        self.booking: Booking | None = None
        self.handoff: QueueEntry | None = None

    async def state_changed(self, snapshot: CallSnapshot) -> None:
        self.snapshot = snapshot

    async def transcript_appended(self, entry: TranscriptEntry) -> None:  # noqa: ARG002
        return None

    async def speak(self, text: str, *, filler: bool = False) -> None:
        if not filler:
            self.spoken.append(text)

    async def booked(self, booking: Booking) -> None:
        self.booking = booking

    async def handed_off(self, entry: QueueEntry) -> None:
        self.handoff = entry
