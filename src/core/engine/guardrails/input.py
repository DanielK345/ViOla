"""Input rails: how much voice a session may hand to a recognizer.

Class notes: an automated agent has to have a *finite cost and a finite
duration*, or a malfunctioning or malicious client can keep a recognition
stream alive forever. These are the two ceilings the gateway checks before
anything reaches a provider — one on a single chunk, one on the session
total. ``docs/specs/10-security.md`` §spam-usage sets the numbers.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AudioBudget:
    """Frame and session ceilings for uploaded voice, in bytes.

    Pure values with two predicates, so the gateway has one place to ask
    "does this fit?" and the accounting (what actually reached the
    recognizer) stays where it already is.
    """

    #: Largest single WebSocket binary frame accepted. A 16 kHz 16-bit mono
    #: recognizer feeds ~1.4 KB chunks; anything this big is not a voice frame.
    max_frame_bytes: int
    #: Total bytes a whole call may hand to the recognizer. The default in
    #: ``viola_api.config`` is ~10 minutes at 32 KB/s.
    max_session_bytes: int

    def check_frame(self, size: int) -> bool:
        """True when one chunk fits within the frame ceiling."""
        return 0 <= size <= self.max_frame_bytes

    def check_session(self, total_sent: int) -> bool:
        """True when the running total still fits within the session ceiling."""
        return 0 <= total_sent <= self.max_session_bytes
