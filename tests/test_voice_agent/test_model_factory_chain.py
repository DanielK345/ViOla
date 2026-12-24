import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from livekit.agents import inference, stt, tts

from src.voice_agent.config import LiveKitVoiceSettings
from src.voice_agent.model_factory import build_stt_chain, build_tts_chain
from src.voice_agent.speech.health import LocalServiceStatus
from src.voice_agent.speech.settings import SpeechAllowlist, SpeechSettings


class Zipformer(stt.STT):
    def __init__(self, *, base_url):
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        self.url = base_url

    async def _recognize_impl(self, *args, **kwargs):
        raise AssertionError


class VieNeu(tts.TTS):
    def __init__(self, **kwargs):
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=48000, num_channels=1)
        self.options = kwargs

    def synthesize(self, *args, **kwargs):
        raise AssertionError


@pytest.fixture
def probe(monkeypatch):
    monkeypatch.setitem(sys.modules, "src.voice_agent.speech.zipformer_stt", SimpleNamespace(ZipformerSTT=Zipformer))
    monkeypatch.setitem(sys.modules, "src.voice_agent.speech.vieneu_tts", SimpleNamespace(VieNeuTTS=VieNeu))
    mock = AsyncMock(return_value=LocalServiceStatus(True, True))
    monkeypatch.setattr("src.voice_agent.model_factory.probe_local_service", mock)
    return mock


async def chains(token="", **overrides):
    settings = LiveKitVoiceSettings(
        _env_file=None, blaze_api_base_url="https://blaze.example", blaze_api_token=token,
        blaze_tts_model="vi", blaze_speaker_id="voice",
    )
    allow = SpeechAllowlist(_env_file=None, local_enabled=True, local_stt_url="http://asr", local_tts_url="http://tts")
    speech = SpeechSettings(**overrides)
    return (
        await build_stt_chain(settings, allow, speech, vad=inference.VAD(model="silero")),
        await build_tts_chain(settings, allow, speech),
    )


@pytest.mark.asyncio
async def test_missing_token_uses_local_directly(probe, caplog):
    (recognizer, stt_ids), (speaker, tts_ids) = await chains()
    assert stt_ids == ["zipformer"] and recognizer.url == "http://asr"
    assert tts_ids == ["vieneu"]
    assert speaker.options == {"base_url": "http://tts", "model": "vieneu-v3-turbo", "voice": "Mai Anh"}
    assert "speech.provider_skipped component=stt id=blaze-stt reason=BLAZE_API_TOKEN_REQUIRED" in caplog.text
    probe.assert_any_await("http://asr", path="/health/ready", timeout=0.5)
    probe.assert_any_await("http://tts", path="/health", timeout=0.5)


@pytest.mark.asyncio
async def test_both_providers_use_native_adapters(probe):
    (recognizer, stt_ids), (speaker, tts_ids) = await chains("configured", max_retries=2, attempt_timeout_seconds=3)
    assert stt_ids == ["blaze-stt", "zipformer"] and isinstance(recognizer, stt.FallbackAdapter)
    assert isinstance(recognizer._stt_instances[1], stt.StreamAdapter)
    assert recognizer._attempt_timeout == 3 and recognizer._max_retry_per_stt == 2
    assert tts_ids == ["blaze-tts", "vieneu"] and isinstance(speaker, tts.FallbackAdapter)
    assert speaker.sample_rate == 48000


@pytest.mark.asyncio
@pytest.mark.parametrize(("ready", "slots", "reason"), [(False, None, "LOCAL_NOT_READY"), (True, 0, "LOCAL_FULL")])
async def test_no_usable_provider(probe, caplog, ready, slots, reason):
    probe.return_value = LocalServiceStatus(True, ready, slots)
    assert await chains() == ((None, []), (None, []))
    assert reason in caplog.text


@pytest.mark.asyncio
async def test_cloud_mode_does_not_probe(probe):
    assert await chains(stt_mode="cloud", tts_mode="cloud") == ((None, []), (None, []))
    probe.assert_not_awaited()
