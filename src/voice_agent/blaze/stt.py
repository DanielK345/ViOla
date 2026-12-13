"""Blaze realtime speech-to-text as a LiveKit ``stt.STT``.

Contract: the first JSON message authenticates (``{"token", "language", "model"}``), the server
answers ``ready`` or ``successful-authentication``, then raw PCM s16le 16 kHz mono goes up as binary
frames and ``{"type": "partial" | "final", "text"}`` comes back. There is no end-of-input message;
closing the socket is the only documented signal. Blaze reports no confidence, so none is invented:
every transcript carries ``confidence=0.0`` and the agent reads that as "unknown".
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import Any

import aiohttp
from livekit import rtc
from livekit.agents import (
    DEFAULT_API_CONNECT_OPTIONS,
    APIConnectionError,
    APIConnectOptions,
    APIStatusError,
    APITimeoutError,
    LanguageCode,
    stt,
    utils,
)
from livekit.agents.types import NOT_GIVEN, NotGivenOr

from src.voice_agent.blaze.common import STT_PATH, SessionProvider, realtime_url
from src.voice_agent.blaze.contract import STT_LANGUAGES, STT_MODEL

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
SUPPORTED_MODEL = STT_MODEL
SUPPORTED_LANGUAGES = STT_LANGUAGES
_READY_EVENTS = frozenset({"ready", "successful-authentication"})


def language_code(language: str) -> str:
    code = language.lower().split("-", 1)[0]
    if code not in SUPPORTED_LANGUAGES:
        raise ValueError(f"Blaze STT does not support language {language!r}.")
    return code


class BlazeSTT(stt.STT):
    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        model: str = SUPPORTED_MODEL,
        language: str = "vi",
        http_session: aiohttp.ClientSession | None = None,
        ready_timeout_seconds: float = 10.0,
    ) -> None:
        super().__init__(
            capabilities=stt.STTCapabilities(streaming=True, interim_results=True, offline_recognize=False)
        )
        if not token.strip():
            raise ValueError("BLAZE_API_TOKEN is not configured.")
        if model != SUPPORTED_MODEL:
            raise ValueError(f"Blaze realtime STT only supports the {SUPPORTED_MODEL} model.")
        self._url = realtime_url(base_url, STT_PATH)
        self._token = token
        self._model = model
        self._language = language_code(language)
        self._ready_timeout = ready_timeout_seconds
        self._sessions = SessionProvider(http_session)

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "Blaze"

    async def _recognize_impl(
        self, buffer: Any, *, language: NotGivenOr[str] = NOT_GIVEN, conn_options: APIConnectOptions
    ) -> stt.SpeechEvent:
        raise NotImplementedError("Blaze STT is realtime only; use stream().")

    def stream(
        self,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> BlazeSpeechStream:
        code = language_code(language) if isinstance(language, str) and language.strip() else self._language
        return BlazeSpeechStream(stt=self, conn_options=conn_options, language=code)

    async def aclose(self) -> None:
        await self._sessions.aclose()
        await super().aclose()


class BlazeSpeechStream(stt.RecognizeStream):
    def __init__(self, *, stt: BlazeSTT, conn_options: APIConnectOptions, language: str) -> None:
        super().__init__(stt=stt, conn_options=conn_options, sample_rate=SAMPLE_RATE)
        self._blaze = stt
        self._language = language
        self._speaking = False

    async def _connect(self) -> aiohttp.ClientWebSocketResponse:
        owner = self._blaze
        session = owner._sessions.get()
        socket: aiohttp.ClientWebSocketResponse | None = None
        try:
            socket = await asyncio.wait_for(session.ws_connect(owner._url), timeout=self._conn_options.timeout)
            await socket.send_str(
                json.dumps({"token": owner._token, "language": self._language, "model": owner._model})
            )
            message = await asyncio.wait_for(socket.receive(), timeout=owner._ready_timeout)
            if message.type != aiohttp.WSMsgType.TEXT:
                raise APIConnectionError("Blaze STT closed during authentication.")
            try:
                event = json.loads(message.data).get("type")
            except (json.JSONDecodeError, AttributeError):
                event = None
            if event not in _READY_EVENTS:
                raise APIStatusError("Blaze STT is not ready.", status_code=401, retryable=False)
            return socket
        except TimeoutError as exc:
            await _close(socket)
            raise APITimeoutError("Blaze STT did not answer in time.") from exc
        except (APIConnectionError, APIStatusError, APITimeoutError):
            await _close(socket)
            raise
        except (aiohttp.ClientError, OSError) as exc:
            await _close(socket)
            raise APIConnectionError("Could not reach Blaze STT.") from exc

    async def _run(self) -> None:
        socket = await self._connect()
        closing = False

        async def send_audio() -> None:
            nonlocal closing
            async for item in self._input_ch:
                if isinstance(item, rtc.AudioFrame):
                    await socket.send_bytes(item.data.tobytes())
            # The contract defines no end-of-input message; closing is the signal.
            closing = True

        async def receive() -> None:
            while True:
                message = await socket.receive()
                if message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSING):
                    if closing:
                        return
                    raise APIStatusError(
                        "Blaze STT closed the connection.", status_code=socket.close_code or -1, retryable=True
                    )
                if message.type == aiohttp.WSMsgType.ERROR:
                    raise APIConnectionError("Blaze STT connection failed.")
                if message.type != aiohttp.WSMsgType.TEXT:
                    continue
                try:
                    self._handle(json.loads(message.data))
                except json.JSONDecodeError:
                    continue

        tasks = [asyncio.create_task(send_audio()), asyncio.create_task(receive())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            await utils.aio.cancel_and_wait(*tasks)
            await _close(socket)

    def _handle(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        kind = payload.get("type")
        text = payload.get("text")
        if kind not in {"partial", "final"} or not isinstance(text, str) or not text.strip():
            return
        data = stt.SpeechData(language=LanguageCode(self._language), text=text.strip(), confidence=0.0)
        if not self._speaking:
            self._speaking = True
            self._event_ch.send_nowait(stt.SpeechEvent(type=stt.SpeechEventType.START_OF_SPEECH))
        if kind == "partial":
            self._event_ch.send_nowait(
                stt.SpeechEvent(type=stt.SpeechEventType.INTERIM_TRANSCRIPT, alternatives=[data])
            )
            return
        self._event_ch.send_nowait(stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT, alternatives=[data]))
        self._event_ch.send_nowait(stt.SpeechEvent(type=stt.SpeechEventType.END_OF_SPEECH))
        self._speaking = False


async def _close(socket: aiohttp.ClientWebSocketResponse | None) -> None:
    if socket is not None:
        with contextlib.suppress(Exception):
            await socket.close()
