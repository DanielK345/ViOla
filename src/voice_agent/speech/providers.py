"""Construct one speech client at a time, without a nested fallback policy."""

from livekit.agents import stt, tts

from src.voice_agent.config import LiveKitVoiceSettings
from src.voice_agent.speech.settings import SpeechAllowlist, SpeechSettings


class ProviderNotConfigured(Exception):  # noqa: N818
    def __init__(self, provider_id: str, reason: str) -> None:
        self.provider_id = provider_id
        self.reason = reason
        super().__init__(provider_id, reason)


def local_endpoint(provider_id: str, allow: SpeechAllowlist) -> tuple[str, str]:
    if not allow.local_enabled:
        raise ProviderNotConfigured(provider_id, "LOCAL_DISABLED")
    if provider_id == "zipformer":
        url, path = allow.local_stt_url, allow.local_stt_health_path
    else:
        url, path = allow.local_tts_url, allow.local_tts_health_path
    if not url.strip():
        raise ProviderNotConfigured(provider_id, "LOCAL_URL_REQUIRED")
    return url, path


def build_stt_provider(
    provider_id: str, settings: LiveKitVoiceSettings, allow: SpeechAllowlist, speech: SpeechSettings
) -> stt.STT:
    from src.voice_agent.model_factory import build_stt

    if provider_id == "zipformer":
        url, _ = local_endpoint(provider_id, allow)
        try:
            from src.voice_agent.speech.zipformer_stt import ZipformerSTT
        except ImportError:
            raise ProviderNotConfigured(provider_id, "LOCAL_PLUGIN_UNAVAILABLE") from None
        return ZipformerSTT(base_url=url)

    providers = {
        "blaze-stt": "blaze",
        "livekit-inference": "livekit",
        "google-stt": "google",
        "elevenlabs-stt": "elevenlabs",
    }
    if provider_id not in providers:
        raise ProviderNotConfigured(provider_id, "UNKNOWN_STT")
    config = settings.model_copy(update={"livekit_stt_provider": providers[provider_id]})
    errors = config.blaze_errors(stt=True, tts=False) if provider_id == "blaze-stt" else config.stt_configuration_errors()
    if errors:
        raise ProviderNotConfigured(provider_id, errors[0])
    try:
        return build_stt(config)
    except Exception:
        # SDK credential errors can contain sensitive details.
        raise ProviderNotConfigured(provider_id, "STT_INIT_FAILED") from None


def build_tts_provider(
    provider_id: str, settings: LiveKitVoiceSettings, allow: SpeechAllowlist, speech: SpeechSettings
) -> tts.TTS:
    from src.voice_agent.model_factory import build_tts

    if provider_id == "vieneu":
        url, _ = local_endpoint(provider_id, allow)
        if speech.local_tts_voice not in allow.local_tts_voices:
            raise ProviderNotConfigured(provider_id, "LOCAL_VOICE_NOT_ALLOWED")
        try:
            from src.voice_agent.speech.vieneu_tts import VieNeuTTS
        except ImportError:
            raise ProviderNotConfigured(provider_id, "LOCAL_PLUGIN_UNAVAILABLE") from None
        return VieNeuTTS(base_url=url, model=allow.local_tts_model, voice=speech.local_tts_voice)

    if provider_id == "blaze-tts":
        if errors := settings.blaze_errors(stt=False, tts=True):
            raise ProviderNotConfigured(provider_id, errors[0])
        config = settings.model_copy(update={"livekit_tts_provider": "blaze"})
    elif provider_id in ("google-gemini-tts", "google-chirp3hd"):
        model, voice = settings.livekit_tts_model, settings.livekit_tts_voice
        if provider_id == "google-chirp3hd" and model != "chirp_3":
            model = settings.livekit_google_tts_fallback_model
            voice = settings.livekit_google_tts_fallback_voice
        if not model or not voice or (model == "chirp_3") != (provider_id == "google-chirp3hd"):
            raise ProviderNotConfigured(provider_id, "GOOGLE_TTS_MODEL_OR_VOICE_INVALID")
        config = settings.model_copy(update={
            "livekit_tts_provider": "google",
            "livekit_tts_model": model,
            "livekit_tts_voice": voice,
            "livekit_google_tts_fallback_model": "",
        })
    else:
        raise ProviderNotConfigured(provider_id, "UNKNOWN_TTS")
    try:
        return build_tts(config)
    except Exception:
        raise ProviderNotConfigured(provider_id, "TTS_INIT_FAILED") from None
