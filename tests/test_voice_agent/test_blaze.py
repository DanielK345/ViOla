"""Blaze STT/TTS adapters against a fake server that speaks the documented wire contract."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

import pytest
from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestServer
from livekit import rtc
from livekit.agents import APIConnectionError, APIConnectOptions, APIStatusError, stt

from src.voice_agent.blaze import BlazeSTT, BlazeTTS
from src.voice_agent.blaze.common import realtime_url

TOKEN = "blaze-test-token"
FAST = APIConnectOptions(max_retry=0, retry_interval=0.0, timeout=2.0)


class FakeBlaze:
    """Records what the client sent and answers like the real service."""

    def __init__(self) -> None:
        self.stt_auth: dict[str, object] | None = None
        self.stt_audio = bytearray()
        self.stt_closed = asyncio.Event()
        self.tts_requests: list[dict[str, object]] = []
        self.tts_closed = asyncio.Event()
        self.reject_token = False
        self.tts_chunks = [b"\x01\x00" * 480, b"\x02\x00" * 480]
        self.hang_after_start = False

    async def stt_handler(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.stt_auth = json.loads((await ws.receive()).data)
        if self.reject_token or self.stt_auth.get("token") != TOKEN:
            await ws.send_str(json.dumps({"type": "error"}))
            await ws.close()
            return ws
        await ws.send_str(json.dumps({"type": "successful-authentication"}))
        replied = False
        async for message in ws:
            if message.type == WSMsgType.BINARY:
                self.stt_audio.extend(message.data)
                if not replied:
                    replied = True
                    await ws.send_str(json.dumps({"type": "partial", "text": "đặt xe"}))
                    await ws.send_str(json.dumps({"type": "partial", "text": ""}))
                    await ws.send_str(json.dumps({"type": "final", "text": "  đặt xe đi Times City "}))
        self.stt_closed.set()
        return ws

    async def tts_handler(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_str(json.dumps({"type": "successful-connection"}))
        auth = json.loads((await ws.receive()).data)
        if self.reject_token or auth.get("token") != TOKEN or auth.get("strategy") != "request":
            await ws.send_str(json.dumps({"type": "error"}))
            await ws.close()
            return ws
        await ws.send_str(json.dumps({"type": "successful-authentication"}))
        self.tts_requests.append(json.loads((await ws.receive()).data))
        await ws.send_str(json.dumps({"type": "processing-request"}))
        await ws.send_str(json.dumps({"status": "started-byte-stream"}))
        for chunk in self.tts_chunks:
            await ws.send_bytes(chunk)
        if self.hang_after_start:
            async for _ in ws:
                pass
            self.tts_closed.set()
            return ws
        await ws.send_str(json.dumps({"status": "finished-byte-stream"}))
        await ws.close()
        self.tts_closed.set()
        return ws


@pytest.fixture
async def blaze() -> AsyncIterator[tuple[FakeBlaze, str]]:
    fake = FakeBlaze()
    app = web.Application()
    app.router.add_get("/v1/stt/realtime", fake.stt_handler)
    app.router.add_get("/v1/tts/realtime", fake.tts_handler)
    server = TestServer(app)
    await server.start_server()
    try:
        yield fake, str(server.make_url("")).rstrip("/")
    finally:
        await server.close()


def _frame(samples: int = 1600) -> rtc.AudioFrame:
    return rtc.AudioFrame(
        data=b"\x05\x00" * samples, sample_rate=16_000, num_channels=1, samples_per_channel=samples
    )


def test_urls_become_websocket_urls_and_garbage_is_refused() -> None:
    assert realtime_url("https://api.blaze.test/", "/v1/stt/realtime") == "wss://api.blaze.test/v1/stt/realtime"
    assert realtime_url("http://127.0.0.1:9", "/v1/tts/realtime") == "ws://127.0.0.1:9/v1/tts/realtime"
    for bad in ("", "api.blaze.test", "ftp://x"):
        with pytest.raises(ValueError):
            realtime_url(bad, "/x")


def test_construction_refuses_missing_configuration() -> None:
    with pytest.raises(ValueError, match="TOKEN"):
        BlazeSTT(base_url="https://x.test", token=" ")
    with pytest.raises(ValueError, match="stt-stream-1.5"):
        BlazeSTT(base_url="https://x.test", token="t", model="other")
    with pytest.raises(ValueError, match="language"):
        BlazeSTT(base_url="https://x.test", token="t", language="fr")
    for kwargs in ({"model": ""}, {"speaker_id": ""}, {"token": ""}):
        args = {"base_url": "https://x.test", "token": "t", "model": "m", "speaker_id": "s", **kwargs}
        with pytest.raises(ValueError):
            BlazeTTS(**args)


async def test_stt_authenticates_streams_pcm_and_maps_partials_and_finals(blaze) -> None:
    fake, url = blaze
    engine = BlazeSTT(base_url=url, token=TOKEN)
    stream = engine.stream(conn_options=FAST)
    stream.push_frame(_frame())

    events: list[stt.SpeechEvent] = []
    async for event in stream:
        events.append(event)
        if event.type == stt.SpeechEventType.END_OF_SPEECH:
            break
    stream.end_input()
    await stream.aclose()
    await asyncio.wait_for(fake.stt_closed.wait(), timeout=2)

    assert fake.stt_auth == {"token": TOKEN, "language": "vi", "model": "stt-stream-1.5"}
    assert len(fake.stt_audio) == 1600 * 2, "16 kHz mono s16le frames are forwarded unchanged"
    kinds = [event.type for event in events]
    assert kinds == [
        stt.SpeechEventType.START_OF_SPEECH,
        stt.SpeechEventType.INTERIM_TRANSCRIPT,
        stt.SpeechEventType.FINAL_TRANSCRIPT,
        stt.SpeechEventType.END_OF_SPEECH,
    ], "an empty hypothesis is dropped"
    final = events[2].alternatives[0]
    assert final.text == "đặt xe đi Times City" and str(final.language) == "vi"
    assert final.confidence == 0.0, "Blaze reports no confidence; none is invented"
    await engine.aclose()


async def test_stt_with_a_wrong_token_fails_without_retrying(blaze) -> None:
    fake, url = blaze
    engine = BlazeSTT(base_url=url, token="wrong")
    stream = engine.stream(conn_options=FAST)
    stream.push_frame(_frame())
    with pytest.raises(APIStatusError) as caught:
        async for _ in stream:
            pass
    assert caught.value.status_code == 401 and caught.value.retryable is False
    await stream.aclose()
    await engine.aclose()


async def test_stt_reports_an_unreachable_server_as_a_connection_error() -> None:
    engine = BlazeSTT(base_url="http://127.0.0.1:9", token=TOKEN)
    stream = engine.stream(conn_options=FAST)
    stream.push_frame(_frame())
    with pytest.raises(APIConnectionError):
        async for _ in stream:
            pass
    await stream.aclose()
    await engine.aclose()


async def test_tts_runs_the_handshake_and_returns_the_pcm_it_streamed(blaze) -> None:
    fake, url = blaze
    engine = BlazeTTS(base_url=url, token=TOKEN, model="vi-model", speaker_id="speaker-9")
    stream = engine.synthesize("Xin chào anh chị", conn_options=FAST)
    frame = await stream.collect()
    await stream.aclose()

    assert fake.tts_requests == [
        {
            "query": "Xin chào anh chị",
            "language": "vi",
            "audio_format": "pcm",
            "audio_quality": 64,
            "audio_speed": "1",
            "speaker_id": "speaker-9",
            "normalization": "basic",
            "model": "vi-model",
        }
    ]
    assert frame.sample_rate == 24_000 and frame.num_channels == 1
    streamed = b"".join(fake.tts_chunks)
    audio = frame.data.tobytes()
    # The emitter pads the last 50 ms frame with silence; everything Blaze sent is there, in order.
    assert audio.startswith(streamed) and not any(audio[len(streamed) :])
    await engine.aclose()


async def test_tts_with_a_wrong_token_is_a_non_retryable_status_error(blaze) -> None:
    _, url = blaze
    engine = BlazeTTS(base_url=url, token="wrong", model="m", speaker_id="s")
    stream = engine.synthesize("xin chào", conn_options=FAST)
    with pytest.raises(APIStatusError) as caught:
        await stream.collect()
    assert caught.value.status_code == 401 and caught.value.retryable is False
    await stream.aclose()
    await engine.aclose()


async def test_closing_a_tts_stream_mid_audio_closes_the_upstream_socket(blaze) -> None:
    """Barge-in: LiveKit cancels the synthesis; the per-utterance socket must go with it."""
    fake, url = blaze
    fake.hang_after_start = True
    engine = BlazeTTS(base_url=url, token=TOKEN, model="m", speaker_id="s")
    stream = engine.synthesize("một câu rất dài", conn_options=FAST)
    iterator = stream.__aiter__()
    first = await asyncio.wait_for(iterator.__anext__(), timeout=2)
    assert first.frame.data.tobytes()

    await stream.aclose()
    await asyncio.wait_for(fake.tts_closed.wait(), timeout=2)
    await engine.aclose()
