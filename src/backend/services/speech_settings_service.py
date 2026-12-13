"""Read and change the speech configuration. Falls back to environment defaults when the database is down."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from src.backend.repositories.persistence_repository import PersistenceRepository
from src.voice_agent.speech.settings import (
    SPEECH_SETTINGS_KEY,
    SpeechAllowlist,
    SpeechSettings,
    SpeechSettingsError,
    validate_speech_settings,
)

logger = logging.getLogger(__name__)

#: A worker rereads this often. Short enough that a dashboard change reaches the next call, long enough that a
#: busy worker does not query the database for every call it starts.
CACHE_TTL_SECONDS = 30.0


@dataclass(frozen=True)
class EffectiveSpeech:
    settings: SpeechSettings
    version: int
    #: "database" when read from the table, "default" when none was saved, "fallback" when the read failed.
    source: str


class SpeechSettingsService:
    def __init__(
        self,
        persistence: PersistenceRepository | None = None,
        allowlist: SpeechAllowlist | None = None,
        *,
        clock: Any = time.monotonic,
    ) -> None:
        self._persistence = persistence
        self._allowlist = allowlist or SpeechAllowlist()
        self._clock = clock
        self._cached: tuple[float, EffectiveSpeech] | None = None

    @property
    def persistence(self) -> PersistenceRepository:
        if self._persistence is None:
            self._persistence = PersistenceRepository()
        return self._persistence

    @property
    def allowlist(self) -> SpeechAllowlist:
        return self._allowlist

    async def get(self, *, use_cache: bool = False) -> EffectiveSpeech:
        """What the next call should use. Never raises: a call must start even when the database is unreachable."""

        now = self._clock()
        if use_cache and self._cached and now - self._cached[0] < CACHE_TTL_SECONDS:
            return self._cached[1]
        try:
            stored = await self.persistence.get_runtime_setting(SPEECH_SETTINGS_KEY)
        except Exception:
            logger.exception("speech settings unavailable; using environment defaults")
            result = EffectiveSpeech(SpeechSettings(), 0, "fallback")
        else:
            result = self._decode(stored)
        self._cached = (now, result)
        return result

    def _decode(self, stored: dict[str, Any] | None) -> EffectiveSpeech:
        if stored is None:
            return EffectiveSpeech(SpeechSettings(), 0, "default")
        try:
            settings = validate_speech_settings(SpeechSettings.model_validate(stored["value"]), self._allowlist)
        except Exception:
            # A stored value that no longer validates (an allowlist shrank, a field was removed) must not
            # take calls down. The defaults are always valid by construction.
            logger.exception("stored speech settings are invalid; using defaults")
            return EffectiveSpeech(SpeechSettings(), int(stored["version"]), "fallback")
        return EffectiveSpeech(settings, int(stored["version"]), "database")

    async def update(self, value: SpeechSettings, *, expected_version: int, admin_id: str) -> EffectiveSpeech:
        """Validate against the allowlist, then store. Raises ``SpeechSettingsError`` or ``SettingVersionConflictError``."""

        validated = validate_speech_settings(value, self._allowlist)
        saved = await self.persistence.put_runtime_setting(
            SPEECH_SETTINGS_KEY,
            validated.model_dump(mode="json"),
            expected_version=expected_version,
            updated_by=admin_id,
        )
        result = EffectiveSpeech(validated, int(saved["version"]), "database")
        self._cached = (self._clock(), result)
        return result

    async def history(self, *, limit: int = 50) -> list[dict[str, Any]]:
        return await self.persistence.list_runtime_setting_audit(SPEECH_SETTINGS_KEY, limit=limit)


__all__ = ["CACHE_TTL_SECONDS", "EffectiveSpeech", "SpeechSettingsError", "SpeechSettingsService"]
