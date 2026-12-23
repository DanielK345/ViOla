import pytest

from src.voice_agent.config import LiveKitVoiceSettings
from src.voice_agent.speech.providers import ProviderNotConfigured, build_stt_provider, build_tts_provider
from src.voice_agent.speech.settings import SpeechAllowlist, SpeechSettings


@pytest.mark.parametrize(("builder", "provider"), [(build_stt_provider, "zipformer"), (build_tts_provider, "vieneu")])
def test_local_requires_opt_in_and_endpoint(builder, provider):
    for enabled, reason in [(False, "LOCAL_DISABLED"), (True, "LOCAL_URL_REQUIRED")]:
        allow = SpeechAllowlist(_env_file=None, local_enabled=enabled, local_stt_url="", local_tts_url="")
        with pytest.raises(ProviderNotConfigured) as exc:
            builder(provider, LiveKitVoiceSettings(_env_file=None), allow, SpeechSettings())
        assert (exc.value.provider_id, exc.value.reason) == (provider, reason)


def test_google_ids_select_individual_models_without_changing_settings(monkeypatch):
    monkeypatch.setattr("src.voice_agent.model_factory.build_tts", lambda config: config)
    settings = LiveKitVoiceSettings(_env_file=None, livekit_tts_model="gemini", livekit_tts_voice="voice")
    for provider, model in [("google-gemini-tts", "gemini"), ("google-chirp3hd", "chirp_3")]:
        config = build_tts_provider(provider, settings, SpeechAllowlist(_env_file=None), SpeechSettings())
        assert config.livekit_tts_provider == "google"
        assert config.livekit_tts_model == model
        assert not config.livekit_google_tts_fallback_model
    assert settings.livekit_google_tts_fallback_model == "chirp_3"
