"""Translate LiveKit session events and metrics into privacy-safe log events."""

from __future__ import annotations

import logging
import time
from typing import Any

from livekit.agents import AgentSession, llm
from livekit.agents.metrics import LLMMetrics, RealtimeModelMetrics, STTMetrics, TTSMetrics, VADMetrics

from src.voice_agent.observability.event_log import SessionEventLog
from src.voice_agent.observability.formatting import (
    _EVENT_NAMES,
    _SAFE_METRIC_FIELDS,
    _debug_text,
    _json_safe,
    _safe_metrics,
    _tool_argument_keys,
)
from src.voice_agent.session_data import AloSMSessionData

logger = logging.getLogger("src.voice_agent.observability")


class LiveKitSessionObserver:
    """Translate public LiveKit session events into a stable, redacted schema."""

    def __init__(
        self,
        event_log: SessionEventLog,
        *,
        tts_voices: dict[str, str] | None = None,
    ) -> None:
        self.event_log = event_log
        self._tts_voices = tts_voices or {}
        self._tool_started_at: dict[str, float] = {}
        self._tool_names: dict[str, str] = {}
        self._last_user_transcript: str | None = None

    def register(self, session: AgentSession[AloSMSessionData]) -> None:
        for event_name in _EVENT_NAMES:
            session.on(event_name, self.record)
        for model in (session.stt, session.llm, session.tts, session.vad):
            if model is not None:
                model.on("metrics_collected", self.record_model_metrics)

    def record(self, event: Any) -> None:
        event_name = str(getattr(event, "type", type(event).__name__))
        created_at = getattr(event, "created_at", None)
        fields = self._event_fields(event_name, event)
        self.event_log.emit(event_name, event_created_at=created_at, **fields)
        self._record_safe_event(event_name, fields, created_at=created_at)

    def _record_observation(self, **kwargs: Any) -> None:
        from src.backend.observability.langfuse_client import record_langfuse_observation

        record_langfuse_observation(
            **kwargs,
            session_id=self.event_log.userdata.app_session_id,
            user_id=self.event_log.userdata.user_id,
            call_id=self.event_log.userdata.call_id,
        )

    def record_model_metrics(self, metrics: object) -> None:
        """Export only numeric/provider metadata from LiveKit model metrics."""

        if isinstance(metrics, TTSMetrics):
            self.record_tts_metrics(metrics)
            return

        metadata = getattr(metrics, "metadata", None)
        model = metadata.model_name if metadata is not None else None
        provider = metadata.model_provider if metadata is not None else None
        if isinstance(metrics, LLMMetrics):
            usage = {
                "input": max(metrics.prompt_tokens - metrics.prompt_cached_tokens, 0),
                "cache_read_input_tokens": metrics.prompt_cached_tokens,
                "output": metrics.completion_tokens,
                "total": metrics.total_tokens,
            }
            attributes = {
                "duration_ms": round(metrics.duration * 1000, 3),
                "ttft_ms": round(metrics.ttft * 1000, 3),
                "cancelled": metrics.cancelled,
                "tokens_per_second": metrics.tokens_per_second,
                "label": metrics.label,
            }
            event_name = "livekit_llm"
        elif isinstance(metrics, RealtimeModelMetrics):
            usage = {
                "input": metrics.input_tokens,
                "output": metrics.output_tokens,
                "total": metrics.total_tokens,
            }
            attributes = {
                "duration_ms": round(metrics.duration * 1000, 3),
                "session_duration_ms": round(metrics.session_duration * 1000, 3),
                "ttft_ms": round(metrics.ttft * 1000, 3),
                "cancelled": metrics.cancelled,
                "tokens_per_second": metrics.tokens_per_second,
                "label": metrics.label,
            }
            event_name = "livekit_realtime_model"
        elif isinstance(metrics, STTMetrics):
            usage = {
                "audio_seconds": metrics.audio_duration,
                "input": metrics.input_tokens,
                "output": metrics.output_tokens,
            }
            attributes = {
                "duration_ms": round(metrics.duration * 1000, 3),
                "audio_duration_ms": round(metrics.audio_duration * 1000, 3),
                "streamed": metrics.streamed,
                "connection_reused": metrics.connection_reused,
                "label": metrics.label,
            }
            event_name = "livekit_stt"
        elif isinstance(metrics, VADMetrics):
            self._record_observation(
                name="livekit_vad",
                observation_type="span",
                attributes={
                    "idle_time_ms": round(metrics.idle_time * 1000, 3),
                    "inference_duration_ms": round(metrics.inference_duration_total * 1000, 3),
                    "inference_count": metrics.inference_count,
                    "label": metrics.label,
                },
                end_timestamp=metrics.timestamp,
                duration_seconds=metrics.inference_duration_total,
            )
            return
        else:
            return

        self._record_observation(
            name=event_name,
            observation_type="generation",
            model=model,
            provider=provider,
            usage_details=usage,
            attributes=attributes,
            end_timestamp=metrics.timestamp,
            duration_seconds=metrics.duration,
        )

    def record_tts_metrics(self, metrics: TTSMetrics) -> None:
        metadata = metrics.metadata
        model = metadata.model_name if metadata is not None else None
        self.event_log.emit(
            "tts_audio_played",
            event_created_at=metrics.timestamp,
            speech_id=metrics.speech_id,
            provider=metadata.model_provider if metadata is not None else None,
            model=model,
            voice=self._tts_voices.get(model or ""),
            ttfb_ms=round(metrics.ttfb * 1000, 3),
            audio_duration_ms=round(metrics.audio_duration * 1000, 3),
            characters_count=metrics.characters_count,
            cancelled=metrics.cancelled,
        )
        metadata = metrics.metadata
        self._record_observation(
            name="livekit_tts",
            observation_type="generation",
            model=metadata.model_name if metadata is not None else None,
            provider=metadata.model_provider if metadata is not None else None,
            usage_details={
                "characters": metrics.characters_count,
                "audio_seconds": metrics.audio_duration,
                "input": metrics.input_tokens,
                "output": metrics.output_tokens,
            },
            attributes={
                "duration_ms": round(metrics.duration * 1000, 3),
                "ttfb_ms": round(metrics.ttfb * 1000, 3),
                "audio_duration_ms": round(metrics.audio_duration * 1000, 3),
                "cancelled": metrics.cancelled,
                "streamed": metrics.streamed,
                "label": metrics.label,
            },
            end_timestamp=metrics.timestamp,
            duration_seconds=metrics.duration,
        )

    def _record_safe_event(self, event_name: str, fields: dict[str, object], *, created_at: float | None) -> None:
        if event_name == "conversation_item_added":
            raw_metrics = fields.get("metrics")
            if not isinstance(raw_metrics, dict) or not raw_metrics:
                return
            metrics = {
                key: round(float(value) * 1000, 3)
                for key, value in raw_metrics.items()
                if key in _SAFE_METRIC_FIELDS and isinstance(value, int | float)
            }
            if metrics:
                self._record_observation(
                    name="livekit_turn_latency",
                    observation_type="span",
                    attributes=metrics,
                    end_timestamp=created_at,
                    duration_seconds=max(metrics.values()) / 1000,
                )
            return

        if event_name == "tool_execution_updated" and fields.get("duration_ms") is not None:
            duration_ms = float(fields["duration_ms"])
            self._record_observation(
                name="livekit_tool",
                observation_type="tool",
                attributes={
                    "duration_ms": duration_ms,
                    "tool_name": str(fields.get("tool_name") or "unknown"),
                    "status": str(fields.get("status") or "unknown"),
                },
                end_timestamp=created_at,
                duration_seconds=duration_ms / 1000,
            )
            return

        if event_name in {"error", "user_transcription_timeout"}:
            self._record_observation(
                name=f"livekit_{event_name}",
                observation_type="event",
                attributes={
                    key: value
                    for key, value in fields.items()
                    if key in {"provider", "model", "error_type", "speech_duration"}
                    and isinstance(value, str | int | float | bool)
                },
                end_timestamp=created_at,
            )

    def _event_fields(self, event_name: str, event: Any) -> dict[str, object]:
        if event_name in {"agent_state_changed", "user_state_changed"}:
            return {"old_state": event.old_state, "new_state": event.new_state}

        if event_name == "user_input_transcribed":
            if event.is_final:
                self._last_user_transcript = event.transcript
            fields: dict[str, object] = {
                "is_final": event.is_final,
                "item_id": event.item_id,
                "language": event.language,
                "transcript_length": len(event.transcript),
            }
            if self.event_log.include_transcripts:
                fields["transcript"] = event.transcript
            return fields

        if event_name == "user_transcription_timeout":
            return {
                "speech_duration": event.speech_duration,
                "vad_speech_started_at": event.vad_speech_started_at,
            }

        if event_name == "conversation_item_added":
            item = event.item
            if not isinstance(item, llm.ChatMessage):
                return {"item_type": getattr(item, "type", type(item).__name__)}
            text = item.text_content or ""
            fields = {
                "item_type": item.type,
                "item_id": item.id,
                "role": item.role,
                "interrupted": item.interrupted,
                "transcript_confidence": item.transcript_confidence,
                "text_length": len(text),
                "metrics": _safe_metrics(item.metrics),
            }
            if self.event_log.include_transcripts:
                fields["text"] = text
            return fields

        if event_name == "speech_created":
            handle = event.speech_handle
            return {
                "speech_id": handle.id,
                "source": event.source,
                "user_initiated": event.user_initiated,
                "allow_interruptions": handle.allow_interruptions,
            }

        if event_name == "agent_false_interruption":
            return {"resumed": event.resumed}

        if event_name == "overlapping_speech":
            return {
                "is_interruption": event.is_interruption,
                "overlap_started_at": event.overlap_started_at,
                "detection_delay": event.detection_delay,
                "prediction_duration": event.prediction_duration,
                "probability": event.probability,
                "num_requests": event.num_requests,
            }

        if event_name == "tool_execution_updated":
            return self._tool_update_fields(event.update)

        if event_name == "function_tools_executed":
            tools = []
            for call, output in event.zipped():
                tools.append(
                    {
                        "call_id": call.call_id,
                        "name": call.name,
                        "status": "missing_output" if output is None else ("error" if output.is_error else "done"),
                    }
                )
            return {"tools": tools}

        if event_name == "session_usage_updated":
            return {"model_usage": _json_safe(event.usage.model_usage)}

        if event_name == "error":
            source = event.source
            return {
                "source_type": type(source).__name__,
                "provider": getattr(source, "provider", None),
                "model": getattr(source, "model", None),
                "error_type": type(event.error).__name__,
            }

        if event_name == "close":
            return {
                "reason": event.reason,
                "error_type": type(event.error).__name__ if event.error is not None else None,
            }

        return {}

    def _tool_update_fields(self, update: Any) -> dict[str, object]:
        update_type = str(update.type)
        if update_type == "tool_call_started":
            call = update.function_call
            self._tool_started_at[call.call_id] = time.monotonic()
            self._tool_names[call.call_id] = call.name
            fields: dict[str, object] = {
                "update_type": update_type,
                "status": "started",
                "call_id": call.call_id,
                "tool_name": call.name,
                "argument_keys": _tool_argument_keys(call.arguments),
            }
            if self.event_log.include_transcripts:
                fields["trigger_transcript"] = _debug_text(self._last_user_transcript or "") or None
                fields["arguments"] = _debug_text(call.arguments)
            return fields

        call_id = str(getattr(update, "call_id", ""))
        fields: dict[str, object] = {
            "update_type": update_type,
            "status": getattr(update, "status", update_type),
            "call_id": call_id or None,
            "tool_name": self._tool_names.get(call_id),
        }
        if update_type in {"tool_call_updated", "tool_call_ended"}:
            message = getattr(update, "message", None)
            if isinstance(message, str):
                fields["message_length"] = len(message)
                if self.event_log.include_transcripts:
                    fields["result"] = _debug_text(message)
        if update_type == "tool_call_ended" and call_id in self._tool_started_at:
            fields["duration_ms"] = round(
                (time.monotonic() - self._tool_started_at.pop(call_id)) * 1000,
                3,
            )
            self._tool_names.pop(call_id, None)
        if update_type == "tool_reply_updated":
            fields = {
                "update_type": update_type,
                "status": update.status,
                "speech_id": update.speech_id,
                "update_count": len(update.update_ids),
            }
        return fields
