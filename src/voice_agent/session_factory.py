"""Build the AgentSession and per-call session data."""

from __future__ import annotations

import json

from livekit.agents import (
    AgentSession,
    APIConnectOptions,
    JobContext,
    inference,
    stt,
    tts,
    vad,
)
from livekit.agents.types import NOT_GIVEN, NotGivenOr
from livekit.agents.utils import is_given
from livekit.agents.voice.agent_session import SessionConnectOptions

from src.voice_agent.config import LiveKitVoiceSettings
from src.voice_agent.model_factory import build_llm, build_stt, build_tts
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.tts_text import address_slash_tts_transform, vietnamese_currency_tts_transform


def build_agent_session(
    settings: LiveKitVoiceSettings,
    *,
    userdata: AloSMSessionData | None = None,
    vad_model: vad.VAD | None = None,
    stt_model: NotGivenOr[stt.STT | None] = NOT_GIVEN,
    tts_model: NotGivenOr[tts.TTS | None] = NOT_GIVEN,
    attempt_timeout_seconds: float | None = None,
) -> AgentSession[AloSMSessionData]:
    """Build the native cascaded pipeline without legacy orchestration adapters."""

    settings.require_configured()
    # Omitted models use the standalone environment configuration. Explicit None disables that direction.
    if not is_given(stt_model):
        stt_model = None if settings.stt_configuration_errors() else build_stt(settings)
    if not is_given(tts_model):
        tts_model = None if settings.speech_configuration_report()["tts"] else build_tts(settings)
    fallback_tts = isinstance(tts_model, tts.FallbackAdapter)
    stt_options = SessionConnectOptions().stt_conn_options
    if isinstance(stt_model, stt.FallbackAdapter):
        stt_options = APIConnectOptions(max_retry=0)
    userdata = userdata or AloSMSessionData(
        app_session_id="local-smoke-session",
        call_id="local-smoke-call",
        user_id="local-smoke-user",
        participant_identity="local-smoke-participant",
        recording_enabled=settings.livekit_record_audio,
        critical_confidence_threshold=settings.livekit_critical_confidence_threshold,
    )
    return AgentSession(
        userdata=userdata,
        vad=vad_model if vad_model is not None else inference.VAD(model="silero"),
        stt=stt_model,
        llm=build_llm(settings),
        tts=tts_model,
        conn_options=SessionConnectOptions(
            stt_conn_options=stt_options,
            tts_conn_options=APIConnectOptions(
                max_retry=0 if fallback_tts else settings.livekit_tts_max_retries,
                retry_interval=settings.livekit_tts_retry_interval_seconds,
                timeout=(attempt_timeout_seconds if fallback_tts else None) or settings.livekit_tts_timeout_seconds,
            )
        ),
        tts_text_transforms=[
            "filter_emoji",
            "filter_markdown",
            address_slash_tts_transform,
            vietnamese_currency_tts_transform,
        ],
        transcription_timeout=settings.livekit_transcription_timeout_seconds,
        turn_handling={
            "turn_detection": settings.livekit_turn_detection,
            "endpointing": {
                "mode": settings.livekit_endpointing_mode,
                "min_delay": settings.livekit_endpointing_min_delay_seconds,
                "max_delay": settings.livekit_endpointing_max_delay_seconds,
            },
            "interruption": {
                "enabled": True,
                "mode": settings.livekit_interruption_mode,
                "min_duration": settings.livekit_interruption_min_duration_seconds,
                "min_words": settings.livekit_interruption_min_words,
                "false_interruption_timeout": 2.0,
                "resume_false_interruption": True,
            },
            # Booking tools can persist a quote and take several seconds.
            # Wait for their result before generating speech so an early
            # preemptive response cannot be cancelled and leave the turn silent.
            "preemptive_generation": {
                "enabled": False,
                "preemptive_tts": False,
            },
        },
    )


def build_session_data(ctx: JobContext, settings: LiveKitVoiceSettings) -> AloSMSessionData:
    """Build privacy-safe business userdata from trusted dispatch metadata."""

    try:
        metadata = json.loads(ctx.job.metadata or "{}")
    except (json.JSONDecodeError, TypeError):
        metadata = {}
    participant = getattr(ctx.job, "participant", None)
    participant_identity = str(getattr(participant, "identity", "") or "unknown-participant")
    app_session_id = str(metadata.get("app_session_id") or ctx.job.id)
    return AloSMSessionData(
        app_session_id=app_session_id,
        call_id=str(ctx.job.id),
        user_id=participant_identity,
        participant_identity=participant_identity,
        consent_granted=True,
        recording_enabled=settings.livekit_record_audio,
        critical_confidence_threshold=settings.livekit_critical_confidence_threshold,
    )
