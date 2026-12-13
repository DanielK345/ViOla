"""Register the UI command RPC methods on the room's local participant."""

from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import ValidationError

from src.core.commands import COMMAND_METHODS, parse_command
from src.voice_agent.booking_core.runtime import CoreRuntime

logger = logging.getLogger(__name__)


def register_command_rpc(participant: Any, runtime: CoreRuntime, *, allowed_identity: str) -> list[str]:
    """Wire each command method. Only the customer of this call may drive it."""

    def make_handler(method: str):  # type: ignore[no-untyped-def]
        async def handler(data: Any) -> str:
            if getattr(data, "caller_identity", allowed_identity) != allowed_identity:
                return json.dumps({"ok": False, "error": "FORBIDDEN"})
            try:
                command = parse_command(method, getattr(data, "payload", None))
            except (ValidationError, ValueError):
                return json.dumps({"ok": False, "error": "INVALID_COMMAND"})
            try:
                return json.dumps(await runtime.apply_command(command), ensure_ascii=False)
            except Exception:
                logger.exception("command failed method=%s", method)
                return json.dumps({"ok": False, "error": "INTERNAL"})

        return handler

    for method in COMMAND_METHODS:
        participant.register_rpc_method(method, make_handler(method))
    return list(COMMAND_METHODS)
