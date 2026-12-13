from __future__ import annotations


class HandoffError(Exception):
    """A handoff operation the caller asked for cannot happen. ``status`` is the HTTP status to answer with."""

    def __init__(self, code: str, message: str, *, status: int) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class HandoffNotFoundError(HandoffError):
    def __init__(self, message: str = "Không tìm thấy yêu cầu chuyển tổng đài viên.") -> None:
        super().__init__("HANDOFF_NOT_FOUND", message, status=404)


class HandoffConflictError(HandoffError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code, message, status=409)
