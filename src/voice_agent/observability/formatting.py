"""Pure helpers that make session events JSON-safe and readable on the console."""

from __future__ import annotations

import json
import math
import re
import time
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel

_EVENT_NAMES = (
    "user_state_changed",
    "agent_state_changed",
    "user_input_transcribed",
    "user_transcription_timeout",
    "conversation_item_added",
    "agent_false_interruption",
    "overlapping_speech",
    "function_tools_executed",
    "session_usage_updated",
    "speech_created",
    "tool_execution_updated",
    "error",
    "close",
)
_SAFE_METRIC_FIELDS = (
    "started_speaking_at",
    "stopped_speaking_at",
    "transcription_delay",
    "end_of_turn_delay",
    "on_user_turn_completed_delay",
    "llm_node_ttft",
    "tts_node_ttfb",
    "playback_latency",
    "e2e_latency",
)

def _safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_.-]+", "_", value).strip("._")
    return (cleaned or "unknown-call")[:96]


def _iso_timestamp(epoch_seconds: float | None = None) -> str:
    timestamp = epoch_seconds if epoch_seconds is not None else time.time()
    return datetime.fromtimestamp(timestamp, tz=UTC).isoformat(timespec="milliseconds")


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, str | bool | int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, BaseModel):
        return _json_safe(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(item) for item in value]
    return str(value)


def _safe_metrics(metrics: dict[str, Any]) -> dict[str, object]:
    return {field: _json_safe(metrics[field]) for field in _SAFE_METRIC_FIELDS if metrics.get(field) is not None}


_MAX_DEBUG_TOOL_TEXT = 500


def _debug_text(value: str) -> str:
    """Keep diagnostic payloads readable without dropping the call signal."""

    compact = " ".join(value.split())
    return compact if len(compact) <= _MAX_DEBUG_TOOL_TEXT else compact[:_MAX_DEBUG_TOOL_TEXT] + "…"


def _tool_argument_keys(arguments: object) -> tuple[str, ...]:
    """Expose only parameter names; tool values can contain customer data."""

    if not isinstance(arguments, str):
        return ()
    try:
        decoded = json.loads(arguments)
    except json.JSONDecodeError:
        return ("invalid_json",)
    if not isinstance(decoded, dict):
        return ("non_object",)
    return tuple(sorted(str(key) for key in decoded))


def _console_message(event_name: str, payload: dict[str, Any]) -> str:
    """Format the few call-path events an operator needs on the terminal."""

    if event_name == "user_input_transcribed":
        stage = "final" if payload.get("is_final") else "partial"
        language = payload.get("language") or "unknown"
        text = payload.get("transcript")
        detail = f" text={text!r}" if isinstance(text, str) else f" chars={payload.get('transcript_length', 0)}"
        return f"USER ASR {stage} lang={language}{detail}"

    if event_name == "tool_execution_updated":
        status = payload.get("status") or "unknown"
        tool_name = payload.get("tool_name") or "unknown"
        parts = [f"TOOL {status}", f"name={tool_name}"]
        if call_id := payload.get("call_id"):
            parts.append(f"call_id={call_id}")
        if trigger_transcript := payload.get("trigger_transcript"):
            parts.append(f"trigger={trigger_transcript!r}")
        if arguments := payload.get("arguments"):
            parts.append(f"input={arguments!r}")
        elif argument_keys := payload.get("argument_keys"):
            argument_names = ",".join(str(key) for key in argument_keys)
            parts.append(f"args={argument_names}")
        if (duration_ms := payload.get("duration_ms")) is not None:
            parts.append(f"duration_ms={duration_ms}")
        if result := payload.get("result"):
            parts.append(f"result={result!r}")
        elif message_length := payload.get("message_length"):
            parts.append(f"message_chars={message_length}")
        return " ".join(parts)

    if event_name == "conversation_item_added" and payload.get("role") == "user":
        text = payload.get("text")
        detail = f" transcript={text!r}" if isinstance(text, str) else f" chars={payload.get('text_length', 0)}"
        confidence = payload.get("transcript_confidence")
        confidence_detail = f" confidence={confidence}" if confidence is not None else ""
        return f"USER TURN{detail}{confidence_detail}"

    if event_name == "conversation_item_added" and payload.get("role") == "assistant":
        text = payload.get("text")
        detail = f" text={text!r}" if isinstance(text, str) else f" chars={payload.get('text_length', 0)}"
        return f"BOT LLM response{detail}"

    if event_name == "user_transcription_timeout":
        return f"ASR timeout speech_duration={payload.get('speech_duration')}"

    if event_name == "error":
        return (
            f"ERROR source={payload.get('source_type') or 'unknown'} "
            f"provider={payload.get('provider') or 'unknown'} "
            f"model={payload.get('model') or 'unknown'} "
            f"type={payload.get('error_type') or 'unknown'}"
        )

    if event_name == "speech_created":
        source = payload.get("source") or "unknown"
        speech_id = payload.get("speech_id") or "unknown"
        return f"BOT TTS queued source={source} speech_id={speech_id}"

    if event_name == "tts_audio_played":
        return (
            f"BOT TTS played speech_id={payload.get('speech_id') or 'unknown'} "
            f"provider={payload.get('provider') or 'unknown'} "
            f"model={payload.get('model') or 'unknown'} "
            f"voice={payload.get('voice') or 'unknown'} "
            f"ttfb_ms={payload.get('ttfb_ms')} "
            f"audio_ms={payload.get('audio_duration_ms')}"
        )

    if event_name == "room_audio_track":
        return (
            f"AUDIO {payload.get('action') or 'unknown'} "
            f"direction={payload.get('direction') or 'unknown'} "
            f"owner={payload.get('owner_identity') or 'unknown'} "
            f"track={payload.get('track_sid') or 'unknown'} "
            f"name={payload.get('track_name') or 'unknown'}"
        )

    terminal_fields = []
    for key in ("old_state", "new_state", "is_final", "role", "status", "resumed"):
        if key in payload:
            terminal_fields.append(f"{key}={payload[key]}")
    if isinstance(payload.get("transcript"), str):
        terminal_fields.append(f"transcript={payload['transcript']!r}")
    suffix = " " + " ".join(terminal_fields) if terminal_fields else ""
    return f"{event_name}{suffix}"


def _should_log_to_console(event_name: str, payload: dict[str, Any]) -> bool:
    return (
        (event_name == "user_input_transcribed" and payload.get("is_final") is True)
        or (
            event_name == "tool_execution_updated"
            and payload.get("update_type") in {"tool_call_started", "tool_call_updated", "tool_call_ended"}
        )
        or event_name
        in {
            "speech_created",
            "tts_audio_played",
            "room_audio_track",
            "error",
            "user_transcription_timeout",
        }
        or (event_name == "conversation_item_added" and payload.get("role") in {"user", "assistant"})
    )
