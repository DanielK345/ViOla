"""Speech policy: what an admin may set, and how a mode turns a list into a provider chain."""

from __future__ import annotations

import pytest

from src.voice_agent.speech.settings import (
    SpeechAllowlist,
    SpeechSettings,
    SpeechSettingsError,
    resolve_chain,
    validate_speech_settings,
)


def allow(**kw: object) -> SpeechAllowlist:
    return SpeechAllowlist(local_enabled=kw.pop("local_enabled", True), **kw)  # type: ignore[arg-type]


def ids(chain) -> list[str]:  # type: ignore[no-untyped-def]
    return [provider.id for provider in chain]


def test_each_mode_filters_the_same_order_differently():
    order = SpeechSettings().stt_order
    assert SpeechSettings().tts_order == ["blaze-tts", "vieneu"]
    assert ids(resolve_chain(order, "auto")) == ["blaze-stt", "zipformer"]
    assert ids(resolve_chain(order, "cloud")) == ["blaze-stt"]
    assert ids(resolve_chain(order, "local")) == ["zipformer"]


def test_an_unknown_provider_id_is_skipped_so_a_newer_setting_cannot_break_an_older_worker():
    assert ids(resolve_chain(["from-the-future", "zipformer"], "auto")) == ["zipformer"]


def test_the_defaults_are_always_valid():
    validate_speech_settings(SpeechSettings(), allow())


def test_local_providers_are_not_selectable_until_the_environment_enables_them():
    with pytest.raises(SpeechSettingsError, match="không được phép"):
        validate_speech_settings(SpeechSettings(), allow(local_enabled=False))
    assert "zipformer" not in ids(allow(local_enabled=False).providers_for("stt"))
    cloud_only = SpeechSettings(
        stt_order=["livekit-inference"], tts_order=["google-gemini-tts", "google-chirp3hd"]
    )
    validate_speech_settings(cloud_only, allow(local_enabled=False))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"stt_order": ["livekit-inference", "livekit-inference"]}, "một lần"),
        ({"stt_order": ["https://evil.example/stt"]}, "không được phép"),
        ({"tts_mode": "local", "tts_order": ["google-gemini-tts"]}, "không còn provider"),
        ({"local_tts_voice": "Giọng nhân bản"}, "Giọng local"),
        ({"attempt_timeout_seconds": 600}, "Timeout"),
        ({"max_retries": 9}, "retry"),
    ],
)
def test_a_value_outside_the_allowlist_is_refused_with_a_readable_reason(change, message):
    with pytest.raises(SpeechSettingsError, match=message):
        validate_speech_settings(SpeechSettings(**change), allow())


def test_the_model_refuses_fields_that_could_carry_a_url_or_key():
    with pytest.raises(ValueError):
        SpeechSettings(base_url="http://169.254.169.254/")  # type: ignore[call-arg]


def test_saved_pre_blaze_order_is_preserved():
    from src.backend.services.speech_settings_service import SpeechSettingsService

    old = SpeechSettings(stt_order=["livekit-inference", "zipformer"],
                         tts_order=["google-gemini-tts", "google-chirp3hd", "vieneu"])
    result = SpeechSettingsService(allowlist=allow())._decode({"version": 7, "value": old.model_dump()})
    assert result.source == "database"
    assert result.settings == old
