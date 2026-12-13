"""The default speech stack (Blaze STT/TTS, Groq LLM) is what the factories build."""

from __future__ import annotations

from livekit.plugins import openai

from src.voice_agent.agent import _recognizer_confidence
from src.voice_agent.blaze import BlazeSTT, BlazeTTS
from src.voice_agent.config import LiveKitVoiceSettings
from src.voice_agent.model_factory import build_llm, build_stt, build_tts, tts_voice_map


def _settings(**overrides: object) -> LiveKitVoiceSettings:
    values: dict[str, object] = {
        "livekit_url": "wss://alosm.test.livekit.cloud",
        "livekit_api_key": "api-key",
        "livekit_api_secret": "test-api-secret-with-at-least-32-bytes",
        "blaze_api_base_url": "https://api.blaze.example",
        "blaze_api_token": "blaze-token",
        "blaze_tts_model": "vi-tts",
        "blaze_speaker_id": "speaker-1",
        "groq_api_key": "groq-key",
    }
    values.update(overrides)
    return LiveKitVoiceSettings(_env_file=None, **values)


def test_stt_and_tts_are_blaze_with_the_configured_model_and_speaker() -> None:
    settings = _settings()

    stt_engine, tts_engine = build_stt(settings), build_tts(settings)

    assert isinstance(stt_engine, BlazeSTT) and stt_engine.model == "stt-stream-1.5"
    assert isinstance(tts_engine, BlazeTTS) and tts_engine.model == "vi-tts"
    assert tts_engine.sample_rate == 24_000
    assert tts_voice_map(settings) == {"vi-tts": "speaker-1"}


def test_the_llm_is_groq_through_the_openai_compatible_endpoint() -> None:
    llm = build_llm(_settings())

    assert isinstance(llm, openai.LLM)
    assert llm.model == "llama-3.3-70b-versatile"
    assert str(llm._client.base_url).startswith("https://api.groq.com/openai/v1")
    assert llm._client.api_key == "groq-key"


def test_a_configured_groq_model_wins_over_the_default() -> None:
    assert build_llm(_settings(livekit_llm_model="llama-3.1-8b-instant")).model == "llama-3.1-8b-instant"


def test_a_recognizer_without_a_score_is_unknown_not_zero_percent() -> None:
    assert _recognizer_confidence(0.0) is None
    assert _recognizer_confidence(None) is None
    assert _recognizer_confidence(0.62) == 0.62
