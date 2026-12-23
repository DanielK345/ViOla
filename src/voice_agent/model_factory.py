"""Factories for LiveKit-native model instances shared by worker and evals."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import TypeVar

from livekit.agents import inference, stt, tts
from livekit.agents import vad as lk_vad

from src.voice_agent.config import LiveKitVoiceSettings
from src.voice_agent.speech.health import probe_local_service
from src.voice_agent.speech.providers import (
    ProviderNotConfigured,
    build_stt_provider,
    build_tts_provider,
    local_endpoint,
)
from src.voice_agent.speech.settings import Component, SpeechAllowlist, SpeechSettings, resolve_chain

logger = logging.getLogger(__name__)
_Model = TypeVar("_Model", stt.STT, tts.TTS)


def build_llm(settings: LiveKitVoiceSettings):
    """Build an LLM through a supported LiveKit provider integration."""

    if settings.livekit_llm_provider == "groq":
        try:
            from livekit.plugins import openai
        except ImportError as exc:  # pragma: no cover - depends on optional plugin
            raise RuntimeError("LIVEKIT_LLM_PROVIDER=groq requires the livekit-plugins-openai package.") from exc
        # Groq speaks the OpenAI chat-completions protocol (the AloSM prototype uses it the same way).
        # Strict tool schemas are an OpenAI-only feature, so they are off, as for the plugin's own
        # compatible-provider constructors.
        return openai.LLM(
            model=settings.llm_model_name,
            api_key=settings.groq_api_key.get_secret_value(),
            base_url=settings.groq_base_url,
            parallel_tool_calls=False,
            _strict_tool_schema=False,
        )

    if settings.livekit_llm_provider == "openai":
        try:
            from livekit.plugins import openai
        except ImportError as exc:  # pragma: no cover - depends on optional plugin
            raise RuntimeError("LIVEKIT_LLM_PROVIDER=openai requires the livekit-plugins-openai package.") from exc
        # The repository currently pins OpenAI SDK 2.20 through aider-chat.
        # Plugin 1.5's Responses event schema is no longer compatible with the
        # current OpenAI wire response, while Chat Completions remains supported
        # and preserves LiveKit function-tool behavior.
        return openai.LLM(
            model=settings.llm_model_name,
            api_key=settings.openai_api_key.get_secret_value(),
            # Booking tools mutate one revisioned business document. LiveKit's
            # documented serial tool loop prevents independent calls from racing
            # the optimistic state revision.
            parallel_tool_calls=False,
        )

    return inference.LLM(
        model=settings.llm_model_name,
        api_key=settings.livekit_api_key.get_secret_value(),
        api_secret=settings.livekit_api_secret.get_secret_value(),
        extra_kwargs={"parallel_tool_calls": False},
    )


def build_tts(settings: LiveKitVoiceSettings):
    """Build TTS: Blaze (the AloSM voice), Google, OpenAI, or LiveKit Inference."""

    if settings.livekit_tts_provider == "blaze":
        from src.voice_agent.blaze import BlazeTTS

        return BlazeTTS(
            base_url=settings.blaze_api_base_url,
            token=settings.blaze_api_token.get_secret_value(),
            model=settings.blaze_tts_model,
            speaker_id=settings.blaze_speaker_id,
        )

    if settings.livekit_tts_provider == "openai":
        try:
            from livekit.plugins import openai
        except ImportError as exc:  # pragma: no cover - depends on optional plugin
            raise RuntimeError("LIVEKIT_TTS_PROVIDER=openai requires the livekit-plugins-openai package.") from exc
        return openai.TTS(
            model=settings.livekit_tts_model,
            voice=settings.livekit_tts_voice,
            api_key=settings.openai_api_key.get_secret_value(),
            instructions="Nói tiếng Việt tự nhiên, rõ ràng, thân thiện và với âm lượng ổn định.",
        )

    if settings.livekit_tts_provider == "google":
        try:
            from google.cloud import texttospeech
            from livekit.plugins import google
        except ImportError as exc:
            raise RuntimeError("LIVEKIT_TTS_PROVIDER=google requires the livekit-plugins-google package.") from exc

        def build_google_tts(model: str, voice: str):
            return google.TTS(
                language=settings.livekit_tts_language,
                voice_name=voice,
                model_name=model,
                audio_encoding=(
                    texttospeech.AudioEncoding.LINEAR16 if model == "chirp_3" else texttospeech.AudioEncoding.PCM
                ),
            )

        primary = build_google_tts(settings.livekit_tts_model, settings.livekit_tts_voice)
        fallback_model = settings.livekit_google_tts_fallback_model
        fallback_voice = settings.livekit_google_tts_fallback_voice
        if (
            settings.livekit_tts_model == "chirp_3"
            or not fallback_model
            or not fallback_voice
            or (settings.livekit_tts_model, settings.livekit_tts_voice) == (fallback_model, fallback_voice)
        ):
            return primary
        return tts.FallbackAdapter(
            [primary, build_google_tts(fallback_model, fallback_voice)],
            max_retry_per_tts=settings.livekit_tts_max_retries,
        )

    return inference.TTS(
        model=settings.livekit_tts_model,
        voice=settings.livekit_tts_voice,
        language=settings.livekit_tts_language,
        api_key=settings.livekit_api_key.get_secret_value(),
        api_secret=settings.livekit_api_secret.get_secret_value(),
    )


def tts_voice_map(settings: LiveKitVoiceSettings) -> dict[str, str]:
    voices = {settings.tts_model_name: settings.tts_voice_name}
    if settings.livekit_tts_provider == "google" and settings.livekit_tts_model != "chirp_3":
        fallback_model = settings.livekit_google_tts_fallback_model
        fallback_voice = settings.livekit_google_tts_fallback_voice
        if fallback_model and fallback_voice:
            voices[fallback_model] = fallback_voice
    return voices


def build_stt(settings: LiveKitVoiceSettings) -> stt.STT:
    """Build the configured STT using the selected provider's own credentials."""

    if settings.livekit_stt_provider == "blaze":
        from src.voice_agent.blaze import BlazeSTT

        return BlazeSTT(
            base_url=settings.blaze_api_base_url,
            token=settings.blaze_api_token.get_secret_value(),
            model=settings.blaze_stt_model,
            language=settings.blaze_stt_language,
        )

    if settings.livekit_stt_provider == "elevenlabs":
        try:
            from livekit.plugins import elevenlabs
        except ImportError as exc:  # pragma: no cover - depends on optional plugin
            raise RuntimeError(
                "LIVEKIT_STT_PROVIDER=elevenlabs requires the livekit-plugins-elevenlabs package."
            ) from exc
        return elevenlabs.STT(
            api_key=settings.eleven_api_key.get_secret_value(),
            model=settings.livekit_stt_model,
            language_code=settings.livekit_stt_language,
            server_vad={
                "vad_silence_threshold_secs": (settings.livekit_stt_server_vad_silence_threshold_seconds),
                "vad_threshold": settings.livekit_stt_server_vad_threshold,
                "min_speech_duration_ms": settings.livekit_stt_server_vad_min_speech_duration_ms,
                "min_silence_duration_ms": settings.livekit_stt_server_vad_min_silence_duration_ms,
            },
        )

    if settings.livekit_stt_provider == "google":
        try:
            from livekit.plugins import google
        except ImportError as exc:  # pragma: no cover - depends on optional plugin
            raise RuntimeError("LIVEKIT_STT_PROVIDER=google requires the livekit-plugins-google package.") from exc
        # BaseSettings reads .env without exporting values process-wide. Google
        # ADC uses this official variable to resolve the Speech v2 recognizer.
        os.environ["GOOGLE_CLOUD_PROJECT"] = settings.google_cloud_project
        return google.STT(
            model=settings.livekit_stt_model,
            languages=settings.livekit_stt_language,
            location=settings.google_stt_location,
            spoken_punctuation=False,
        )

    return inference.STT(
        model=settings.livekit_stt_model,
        language=settings.livekit_stt_language,
        api_key=settings.livekit_api_key.get_secret_value(),
        api_secret=settings.livekit_api_secret.get_secret_value(),
    )


async def _build_providers(
    component: Component,
    builder: Callable[[str, LiveKitVoiceSettings, SpeechAllowlist, SpeechSettings], _Model],
    settings: LiveKitVoiceSettings,
    allow: SpeechAllowlist,
    speech: SpeechSettings,
) -> tuple[list[_Model], list[str]]:
    order, mode = (speech.stt_order, speech.stt_mode) if component == "stt" else (speech.tts_order, speech.tts_mode)
    models: list[_Model] = []
    ids: list[str] = []
    for provider in resolve_chain(order, mode):
        try:
            if provider.kind == "local":
                url, path = local_endpoint(provider.id, allow)
                status = await probe_local_service(url, path=path, timeout=0.5)
                if not status.ready:
                    raise ProviderNotConfigured(provider.id, "LOCAL_NOT_READY")
                if status.free_slots is not None and status.free_slots < speech.admission_min_free_slots:
                    raise ProviderNotConfigured(provider.id, "LOCAL_FULL")
            model = builder(provider.id, settings, allow, speech)
        except ProviderNotConfigured as exc:
            logger.warning("speech.provider_skipped component=%s id=%s reason=%s", component, provider.id, exc.reason)
            continue
        models.append(model)
        ids.append(provider.id)
    return models, ids


async def build_stt_chain(
    settings: LiveKitVoiceSettings, allow: SpeechAllowlist, speech: SpeechSettings, *, vad: lk_vad.VAD
) -> tuple[stt.STT | None, list[str]]:
    models, ids = await _build_providers("stt", build_stt_provider, settings, allow, speech)
    if len(models) < 2:
        return (models[0] if models else None), ids
    return stt.FallbackAdapter(
        models, vad=vad, attempt_timeout=speech.attempt_timeout_seconds,
        max_retry_per_stt=speech.max_retries, retry_interval=5,
    ), ids


async def build_tts_chain(
    settings: LiveKitVoiceSettings, allow: SpeechAllowlist, speech: SpeechSettings
) -> tuple[tts.TTS | None, list[str]]:
    models, ids = await _build_providers("tts", build_tts_provider, settings, allow, speech)
    if len(models) < 2:
        return (models[0] if models else None), ids
    return tts.FallbackAdapter(models, max_retry_per_tts=speech.max_retries), ids
