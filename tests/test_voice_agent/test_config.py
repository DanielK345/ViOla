import pytest
from pydantic import ValidationError

from src.voice_agent.config import LiveKitVoiceSettings


def settings(**overrides: object) -> LiveKitVoiceSettings:
    return LiveKitVoiceSettings(_env_file=None, **overrides)


def test_livekit_configuration_fails_closed_when_required_values_are_missing() -> None:
    config = settings()

    assert config.configuration_errors() == [
        "LIVEKIT_URL_REQUIRED",
        "LIVEKIT_API_KEY_REQUIRED",
        "LIVEKIT_API_SECRET_REQUIRED",
        "GROQ_API_KEY_REQUIRED_FOR_GROQ_LLM",
    ]
    with pytest.raises(ValueError, match="LIVEKIT_URL_REQUIRED"):
        config.require_configured()


def test_livekit_accepts_complete_native_pipeline_configuration() -> None:
    config = settings(
        livekit_url="wss://alosm.example.livekit.cloud",
        livekit_api_key="api-key",
        livekit_api_secret="api-secret",
        livekit_stt_provider="livekit",
        livekit_llm_provider="livekit",
        livekit_llm_model="provider/llm-model",
        livekit_tts_provider="google",
        livekit_tts_model="provider/tts-model",
        livekit_tts_voice="vi-voice",
    )

    assert config.configuration_errors() == []
    assert config.livekit_turn_detection == "vad"
    assert config.livekit_interruption_mode == "vad"
    assert config.livekit_endpointing_mode == "fixed"
    assert config.livekit_endpointing_min_delay_seconds == 0.25
    assert config.livekit_endpointing_max_delay_seconds == 1.0
    assert config.livekit_stt_server_vad_silence_threshold_seconds == 1.0
    assert config.livekit_stt_server_vad_threshold == 0.4
    assert config.livekit_stt_server_vad_min_speech_duration_ms == 250
    assert config.livekit_stt_server_vad_min_silence_duration_ms == 1000
    assert config.livekit_interruption_min_duration_seconds == 0.5
    assert config.livekit_transcription_timeout_seconds == 5.0
    assert config.livekit_stt_language == "multi"
    assert config.livekit_tts_language == "vi"
    assert config.livekit_record_audio is False
    assert config.livekit_record_transcript is False
    assert config.livekit_debug_event_log is False
    assert config.livekit_debug_transcripts is False
    assert config.livekit_delete_room_on_close is False
    assert config.voice_transcript_rewrite_enabled is True
    assert config.voice_transcript_rewrite_timeout_seconds == 2.0
    assert config.voice_transcript_rewrite_reasoning_effort == "low"
    assert config.voice_transcript_rewrite_context_window_turns == 3
    assert config.livekit_debug_log_dir.as_posix() == "logs/livekit"
    config.require_configured()


def test_livekit_url_must_use_websocket_scheme() -> None:
    config = settings(
        livekit_url="https://alosm.example.livekit.cloud",
        livekit_api_key="api-key",
        livekit_api_secret="api-secret",
        livekit_stt_provider="livekit",
        livekit_llm_provider="livekit",
        livekit_tts_provider="google",
        livekit_llm_model="llm",
        livekit_tts_model="tts",
        livekit_tts_voice="voice",
    )

    assert config.configuration_errors() == ["LIVEKIT_URL_MUST_USE_WS"]


def test_semantic_turn_detection_cannot_be_selected_by_configuration() -> None:
    with pytest.raises(ValidationError):
        settings(livekit_turn_detection="semantic")


def test_endpointing_max_delay_cannot_be_lower_than_minimum() -> None:
    config = settings(
        livekit_endpointing_min_delay_seconds=1.5,
        livekit_endpointing_max_delay_seconds=1.0,
    )

    assert "LIVEKIT_ENDPOINTING_MAX_MUST_NOT_BE_LOWER_THAN_MIN" in config.configuration_errors()


def test_debug_transcripts_require_explicit_event_log_opt_in() -> None:
    config = settings(livekit_debug_transcripts=True)

    assert "LIVEKIT_DEBUG_TRANSCRIPTS_REQUIRES_EVENT_LOG" in config.configuration_errors()


def test_openai_llm_provider_requires_its_own_api_key() -> None:
    config = settings(livekit_llm_provider="openai", openai_api_key="")

    assert "OPENAI_API_KEY_REQUIRED_FOR_OPENAI_PROVIDER" in config.configuration_errors()


def test_openai_tts_provider_requires_its_own_api_key() -> None:
    config = settings(livekit_tts_provider="openai", openai_api_key="")

    assert "OPENAI_API_KEY_REQUIRED_FOR_OPENAI_PROVIDER" in config.speech_configuration_report()["tts"]
    assert "OPENAI_API_KEY_REQUIRED_FOR_OPENAI_PROVIDER" not in config.configuration_errors()


def test_standalone_google_stt_benchmark_does_not_require_llm_or_tts() -> None:
    config = settings(
        livekit_stt_provider="google",
        livekit_stt_model="chirp_2",
        livekit_stt_language="vi-VN",
        google_cloud_project="project-id",
        google_stt_location="asia-southeast1",
    )

    assert config.stt_configuration_errors() == []
    config.require_stt_configured()


def test_elevenlabs_stt_requires_its_own_api_key() -> None:
    config = settings(
        livekit_stt_provider="elevenlabs",
        livekit_stt_model="scribe_v2_realtime",
        eleven_api_key="",
    )

    assert "ELEVEN_API_KEY_REQUIRED_FOR_ELEVENLABS_STT" in config.stt_configuration_errors()


def test_livekit_inference_stt_requires_livekit_credentials() -> None:
    config = settings(
        livekit_stt_provider="livekit",
        livekit_api_key="api-key",
        livekit_api_secret="api-secret",
    )

    assert config.stt_configuration_errors() == []


def test_booking_core_defaults_to_core_and_accepts_only_known_modes() -> None:
    assert settings().booking_core == "core"
    assert settings(booking_core="legacy").booking_core == "legacy"
    assert settings(booking_core="shadow").booking_core == "shadow"
    with pytest.raises(ValidationError):
        settings(booking_core="both")


BLAZE_AND_GROQ = {
    "livekit_url": "wss://alosm.example.livekit.cloud",
    "livekit_api_key": "api-key",
    "livekit_api_secret": "api-secret",
    "blaze_api_base_url": "https://api.blaze.example",
    "blaze_api_token": "blaze-token",
    "blaze_tts_model": "vi-tts",
    "blaze_speaker_id": "speaker-1",
    "groq_api_key": "groq-key",
}


def test_the_default_speech_stack_is_blaze_stt_and_tts_with_a_groq_llm() -> None:
    config = settings(**BLAZE_AND_GROQ)

    assert (config.livekit_stt_provider, config.livekit_tts_provider, config.livekit_llm_provider) == (
        "blaze",
        "blaze",
        "groq",
    )
    assert config.configuration_errors() == []
    assert config.stt_model_name == "stt-stream-1.5" and config.stt_language_code == "vi"
    assert (config.tts_model_name, config.tts_voice_name) == ("vi-tts", "speaker-1")
    assert config.llm_model_name == "llama-3.3-70b-versatile", "Groq has a default model; it can be overridden"
    assert settings(**BLAZE_AND_GROQ, livekit_llm_model="other-model").llm_model_name == "other-model"
    assert config.groq_base_url == "https://api.groq.com/openai/v1"


def test_blaze_and_groq_each_name_exactly_what_is_missing() -> None:
    config = settings(**{**BLAZE_AND_GROQ, "blaze_api_token": "", "blaze_speaker_id": "", "groq_api_key": ""})

    assert config.configuration_errors() == ["GROQ_API_KEY_REQUIRED_FOR_GROQ_LLM"]
    assert config.speech_configuration_report() == {
        "stt": ["BLAZE_API_TOKEN_REQUIRED"],
        "tts": ["BLAZE_API_TOKEN_REQUIRED", "BLAZE_SPEAKER_ID_REQUIRED"],
    }


def test_blaze_rejects_an_unsupported_stt_model_language_or_url() -> None:
    config = settings(
        **{**BLAZE_AND_GROQ, "blaze_stt_model": "stt-v9", "blaze_stt_language": "fr", "blaze_api_base_url": "blaze"}
    )

    assert {"BLAZE_STT_MODEL_UNSUPPORTED", "BLAZE_STT_LANGUAGE_UNSUPPORTED", "BLAZE_API_BASE_URL_INVALID"} <= set(
        config.speech_configuration_report()["stt"]
    )


def test_blaze_credentials_are_only_required_for_the_parts_that_use_blaze() -> None:
    other = settings(
        livekit_stt_provider="google",
        livekit_tts_provider="google",
        livekit_tts_model="chirp_3",
        livekit_tts_voice="vi-voice",
        google_cloud_project="project",
        livekit_llm_provider="openai",
        livekit_llm_model="gpt-4.1-mini",
        openai_api_key="key",
        livekit_url="wss://x.example",
        livekit_api_key="k",
        livekit_api_secret="s",
    )
    assert other.configuration_errors() == []

    stt_only = settings(livekit_tts_provider="google", **BLAZE_AND_GROQ, livekit_tts_model="chirp_3")
    assert "BLAZE_TTS_MODEL_REQUIRED" not in stt_only.configuration_errors()


def test_standalone_blaze_stt_benchmark_needs_only_the_blaze_stt_settings() -> None:
    config = settings(blaze_api_base_url="https://api.blaze.example", blaze_api_token="token")

    assert config.stt_configuration_errors() == []
    config.require_stt_configured()
    assert "BLAZE_API_TOKEN_REQUIRED" in settings(blaze_api_base_url="https://x.example").stt_configuration_errors()

