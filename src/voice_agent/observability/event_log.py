"""Crash-tolerant JSONL event log for one LiveKit AgentSession."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

from src.voice_agent.observability.formatting import (
    _console_message,
    _iso_timestamp,
    _json_safe,
    _safe_filename,
    _should_log_to_console,
)
from src.voice_agent.session_data import AloSMSessionData

logger = logging.getLogger("src.voice_agent.observability")


class SessionEventLog:
    """Append crash-tolerant JSON lines without changing the media pipeline."""

    def __init__(
        self,
        *,
        enabled: bool,
        include_transcripts: bool,
        directory: Path,
        userdata: AloSMSessionData,
        room_name: str,
    ) -> None:
        self.enabled = enabled
        self.include_transcripts = include_transcripts
        self.directory = directory
        self.userdata = userdata
        self.room_name = room_name
        self.path = directory / f"{_safe_filename(userdata.call_id)}.jsonl"
        self._started_monotonic = time.monotonic()
        self._queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=1000)
        self._writer_task: asyncio.Task[None] | None = None
        self._accepting = False

    async def start(self) -> None:
        if not self.enabled or self._writer_task is not None:
            return
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self._accepting = True
            self._writer_task = asyncio.create_task(
                self._write_loop(),
                name=f"livekit-jsonl-{_safe_filename(self.userdata.call_id)}",
            )
            self.emit(
                "event_log_started",
                include_transcripts=self.include_transcripts,
                log_path=str(self.path),
            )
        except Exception:
            self._accepting = False
            self.enabled = False
            logger.exception("failed to start LiveKit JSONL event log")

    def emit(
        self,
        event_name: str,
        *,
        event_created_at: float | None = None,
        **fields: object,
    ) -> None:
        if not self.enabled or not self._accepting:
            return
        payload = {
            "schema_version": "1",
            "timestamp": _iso_timestamp(event_created_at),
            "elapsed_ms": round((time.monotonic() - self._started_monotonic) * 1000, 3),
            "event": event_name,
            "app_session_id": self.userdata.app_session_id,
            "call_id": self.userdata.call_id,
            "room_name": self.room_name,
            **{key: _json_safe(value) for key, value in fields.items()},
        }
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        try:
            self._queue.put_nowait(line)
        except asyncio.QueueFull:
            logger.warning("LiveKit JSONL event queue full", extra={"call_id": self.userdata.call_id})
            return

        if not _should_log_to_console(event_name, payload):
            return

        console_message = _console_message(event_name, payload)
        console_level = logging.WARNING if event_name in {"error", "user_transcription_timeout"} else logging.INFO
        logger.log(console_level, "[voice:%s] %s", self.userdata.call_id, console_message)

    async def close(self, reason: str = "") -> None:
        if not self.enabled or self._writer_task is None or not self._accepting:
            return
        self.emit("event_log_stopping", reason=reason or None)
        self._accepting = False
        await self._queue.put(None)
        try:
            await self._writer_task
        finally:
            self._writer_task = None

    async def _write_loop(self) -> None:
        try:
            with self.path.open("a", encoding="utf-8", buffering=1) as stream:
                while True:
                    line = await self._queue.get()
                    if line is None:
                        return
                    stream.write(line + "\n")
                    stream.flush()
        except Exception:
            logger.exception("LiveKit JSONL event writer failed", extra={"path": str(self.path)})
