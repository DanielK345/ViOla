"""Typed error surface shared by tools, routes and the WebSocket gateway.

The codes match ``web-v2/src/api/contracts.ts`` (``ApiError``) so the client
can render one recoverable message per failure without string matching.
"""

from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    INVALID_INPUT = "INVALID_INPUT"
    UNAUTHORIZED = "UNAUTHORIZED"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    UNAVAILABLE = "UNAVAILABLE"


class EngineError(Exception):
    """An error the customer or operator is allowed to see.

    ``message`` is Vietnamese customer-facing copy. It must never contain raw
    PII, a provider payload or a stack detail.
    """

    def __init__(self, code: ErrorCode, message: str, *, recoverable: bool = True) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.recoverable = recoverable


class BookingNotAllowed(EngineError):  # noqa: N818 - public name kept for parity with AloSM
    """A ride was requested while a booking precondition was unmet.

    Product invariant (``AGENTS.md``): never book until both pickup and
    destination are normalized *and* explicitly confirmed. ``blockers`` lists
    every unmet precondition rather than only the first, so the operator
    console can show the full reason.
    """

    def __init__(self, blockers: list[str]) -> None:
        super().__init__(ErrorCode.INVALID_INPUT, " ".join(blockers), recoverable=True)
        self.blockers = blockers
