"""Blaze realtime text-to-speech as a LiveKit ``tts.TTS``.

One upstream WebSocket per utterance, which makes barge-in deterministic: LiveKit cancels the
synthesis task and the socket closes with it (the contract has no in-band cancel). The handshake is
four question-and-answer steps before the first audio byte:

    open -> ``successful-connection`` -> token -> ``successful-authentication``
         -> request -> ``processing-request`` -> ``started-byte-stream`` -> PCM frames
         -> ``finished-byte-stream``
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging

import aiohttp
from livekit.agents import (
    DEFAULT_API_CONNECT_OPTIONS,
    APIConnectionError,
    APIConnectOptions,
    APIStatusError,
    APITimeoutError,
    tts,
    utils,
)

from src.voice_agent.blaze.common import TTS_PATH, SessionProvider, realtime_url

logger = logging.getLogger(__name__)

SAMPLE_RATE = 24_000
_AUDIO_IDLE_TIMEOUT_SECONDS = 60.0


class BlazeTTS(tts.TTS):
    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        model: str,
        speaker_id: str,
        language: str = "vi",
        audio_quality: int = 64,
        audio_speed: str = "1",
        normalization: str = "basic",
        http_session: aiohttp.ClientSession | None = None,
    ) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=SAMPLE_RATE,
            num_channels=1,
        )
        if not token.strip():
            raise ValueError("BLAZE_API_TOKEN is not configured.")
        if not model.strip():
            raise ValueError("BLAZE_TTS_MODEL is not configured.")
        if not speaker_id.strip():
            raise ValueError("BLAZE_SPEAKER_ID is not configured.")
        self._url = realtime_url(base_url, TTS_PATH)
        self._token = token
        self._model = model
        self._speaker_id = speaker_id
        self._request_options = {
            "language": language,
            "audio_format": "pcm",
            "audio_quality": audio_quality,
            "audio_speed": audio_speed,
            "normalization": normalization,
        }
        self._sessions = SessionProvider(http_session)

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "Blaze"

    @property
    def voice_signature(self) -> str:
        """Everything that decides the sound, so a cache keyed on it never mixes two voices."""
        opts = self._request_options
        return "|".join(
            [self._model, self._speaker_id, opts["language"], opts["audio_format"], str(opts["audio_quality"]),
             opts["audio_speed"], opts["normalization"], str(SAMPLE_RATE)]
        )

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> BlazeChunkedStream:
        return BlazeChunkedStream(tts=self, input_text=text, conn_options=conn_options)

    async def aclose(self) -> None:
        await self._sessions.aclose()
        await super().aclose()


class BlazeChunkedStream(tts.ChunkedStream):
    def __init__(self, *, tts: BlazeTTS, input_text: str, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._blaze = tts

    async def _expect(self, socket: aiohttp.ClientWebSocketResponse, wanted: str, *, field: str = "type") -> None:
        message = await asyncio.wait_for(socket.receive(), timeout=self._conn_options.timeout)
        if message.type != aiohttp.WSMsgType.TEXT:
            raise APIConnectionError("Blaze TTS closed during the handshake.")
        try:
            value = json.loads(message.data)
        except json.JSONDecodeError as exc:
            raise APIConnectionError("Blaze TTS sent unreadable data.") from exc
        if not isinstance(value, dict) or value.get(field) != wanted:
            if wanted == "successful-authentication":
                raise APIStatusError("Blaze TTS refused the token.", status_code=401, retryable=False)
            raise APIConnectionError(f"Blaze TTS did not confirm {wanted}.")

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        blaze = self._blaze
        session = blaze._sessions.get()
        output_emitter.initialize(
            request_id=utils.shortuuid(),
            sample_rate=SAMPLE_RATE,
            num_channels=1,
            mime_type="audio/pcm",
        )
        socket: aiohttp.ClientWebSocketResponse | None = None
        try:
            socket = await asyncio.wait_for(
                session.ws_connect(blaze._url, heartbeat=None), timeout=self._conn_options.timeout
            )
            await self._expect(socket, "successful-connection")
            await socket.send_str(json.dumps({"token": blaze._token, "strategy": "request"}))
            await self._expect(socket, "successful-authentication")
            await socket.send_str(
                json.dumps(
                    {
                        "query": self._input_text,
                        **blaze._request_options,
                        "speaker_id": blaze._speaker_id,
                        "model": blaze._model,
                    },
                    ensure_ascii=False,
                )
            )
            await self._expect(socket, "processing-request")
            await self._expect(socket, "started-byte-stream", field="status")

            while True:
                message = await asyncio.wait_for(socket.receive(), timeout=_AUDIO_IDLE_TIMEOUT_SECONDS)
                if message.type == aiohttp.WSMsgType.BINARY:
                    output_emitter.push(message.data)
                    continue
                if message.type != aiohttp.WSMsgType.TEXT:
                    raise APIConnectionError("Blaze TTS connection ended before the audio finished.")
                try:
                    payload = json.loads(message.data)
                except json.JSONDecodeError:
                    continue
                event = payload.get("type") or payload.get("status")
                if event == "finished-byte-stream":
                    output_emitter.flush()
                    return
                if event in {"failed-request", "internal-error"}:
                    raise APIConnectionError("Blaze TTS could not create the audio.")
        except TimeoutError as exc:
            raise APITimeoutError("Blaze TTS answered too slowly.") from exc
        except (APIConnectionError, APIStatusError, APITimeoutError):
            raise
        except (aiohttp.ClientError, OSError) as exc:
            raise APIConnectionError("Could not reach Blaze TTS.") from exc
        finally:
            if socket is not None:
                with contextlib.suppress(Exception):
                    await socket.close()
