"""Shared helpers for the Blaze realtime adapters."""

from __future__ import annotations

from urllib.parse import urlparse, urlunparse

import aiohttp
from livekit.agents import utils

STT_PATH = "/v1/stt/realtime"
TTS_PATH = "/v1/tts/realtime"


def realtime_url(base_url: str, path: str) -> str:
    """``https://host`` -> ``wss://host<path>``. Rejects anything that is not an http(s)/ws(s) URL."""
    parsed = urlparse(base_url.strip().rstrip("/"))
    scheme = {"https": "wss", "http": "ws", "wss": "wss", "ws": "ws"}.get(parsed.scheme)
    if not scheme or not parsed.netloc:
        raise ValueError("BLAZE_API_BASE_URL is not a valid URL.")
    return urlunparse((scheme, parsed.netloc, path, "", "", ""))


class SessionProvider:
    """Reuse the job's shared HTTP session, or own one when running outside a job (tests, scripts)."""

    def __init__(self, session: aiohttp.ClientSession | None = None) -> None:
        self._session = session
        self._owned: aiohttp.ClientSession | None = None

    def get(self) -> aiohttp.ClientSession:
        if self._session is not None:
            return self._session
        try:
            return utils.http_context.http_session()
        except RuntimeError:
            if self._owned is None or self._owned.closed:
                self._owned = aiohttp.ClientSession()
            return self._owned

    async def aclose(self) -> None:
        if self._owned is not None and not self._owned.closed:
            await self._owned.close()
