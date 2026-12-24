"""The speech configuration an admin may change, and what it resolves to.

Everything here is pure: no database, no network, no LiveKit. The admin API validates a change with
``validate_speech_settings`` and the worker turns the stored value into provider chains with ``resolve_chain``.
Credentials, URLs and model paths never appear in this module's types: an admin picks among identifiers the
environment already allows, so the dashboard cannot point the worker at a service nobody approved.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Mode = Literal["cloud", "auto", "local"]
Kind = Literal["cloud", "local"]
Component = Literal["stt", "tts"]

SPEECH_SETTINGS_KEY = "speech"


class ProviderInfo(BaseModel):
    """One selectable provider. ``id`` is what the dashboard stores; the worker maps it to a client."""

    model_config = ConfigDict(frozen=True)

    id: str
    component: Component
    kind: Kind
    label: str


# The only providers the worker knows how to build. Adding one means adding a builder, not editing a setting.
PROVIDERS: tuple[ProviderInfo, ...] = (
    ProviderInfo(id="blaze-stt", component="stt", kind="cloud", label="Blaze STT"),
    ProviderInfo(id="elevenlabs-stt", component="stt", kind="cloud", label="ElevenLabs STT"),
    ProviderInfo(id="livekit-inference", component="stt", kind="cloud", label="LiveKit Inference (Deepgram Nova-3)"),
    ProviderInfo(id="google-stt", component="stt", kind="cloud", label="Google Cloud Speech"),
    ProviderInfo(id="zipformer", component="stt", kind="local", label="ZipFormer 30M (local, offline)"),
    ProviderInfo(id="blaze-tts", component="tts", kind="cloud", label="Blaze TTS"),
    ProviderInfo(id="google-gemini-tts", component="tts", kind="cloud", label="Google Gemini TTS"),
    ProviderInfo(id="google-chirp3hd", component="tts", kind="cloud", label="Google Chirp 3 HD"),
    ProviderInfo(id="vieneu", component="tts", kind="local", label="VieNeu-TTS v3 Turbo (local)"),
)
_BY_ID = {provider.id: provider for provider in PROVIDERS}


class SpeechAllowlist(BaseSettings):
    """Environment-declared limits on what the dashboard can select. Read once per process."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", env_prefix="SPEECH_")

    #: Local providers are off until someone deploys the service and turns this on.
    local_enabled: bool = False
    #: Where the local services listen. Environment only: an admin can never point the worker elsewhere.
    local_stt_url: str = ""
    local_tts_url: str = ""
    local_tts_model: str = "vieneu-v3-turbo"
    local_stt_health_path: str = "/health/ready"
    local_tts_health_path: str = "/health"
    #: Must match GET /v1/voices. Preset voices the local TTS may use. Voice cloning is never offered.
    local_tts_voices: tuple[str, ...] = ("Mai Anh",)
    #: Bounds on the numbers an admin may enter.
    max_attempt_timeout_seconds: float = 30.0
    max_retries: int = 3

    def providers_for(self, component: Component) -> list[ProviderInfo]:
        return [
            provider
            for provider in PROVIDERS
            if provider.component == component and (provider.kind == "cloud" or self.local_enabled)
        ]


class SpeechSettings(BaseModel):
    """What the dashboard edits. Applies to calls that start after the change, never to a call in progress."""

    model_config = ConfigDict(extra="forbid")

    stt_mode: Mode = "auto"
    tts_mode: Mode = "auto"
    #: Preference order. A mode filters this list; it never adds a provider that is not in it.
    stt_order: list[str] = Field(default_factory=lambda: ["blaze-stt", "zipformer"])
    tts_order: list[str] = Field(default_factory=lambda: ["blaze-tts", "vieneu"])
    local_tts_voice: str = "Mai Anh"
    #: How long one provider may take before the next is tried.
    attempt_timeout_seconds: float = Field(default=8.0, gt=0)
    max_retries: int = Field(default=1, ge=0)
    #: A new call is refused local speech when fewer than this many local slots are free.
    admission_min_free_slots: int = Field(default=1, ge=0)


class SpeechSettingsError(ValueError):
    """The change is not allowed. The message is safe to show to an admin."""


def validate_speech_settings(value: SpeechSettings, allowlist: SpeechAllowlist) -> SpeechSettings:
    for component, order, mode in (("stt", value.stt_order, value.stt_mode), ("tts", value.tts_order, value.tts_mode)):
        allowed = {provider.id: provider for provider in allowlist.providers_for(component)}  # type: ignore[arg-type]
        if len(set(order)) != len(order):
            raise SpeechSettingsError(f"{component}: mỗi provider chỉ xuất hiện một lần")
        unknown = [provider_id for provider_id in order if provider_id not in allowed]
        if unknown:
            raise SpeechSettingsError(f"{component}: provider không được phép: {', '.join(unknown)}")
        if not resolve_chain(order, mode):
            raise SpeechSettingsError(f"{component}: chế độ '{mode}' không còn provider nào trong danh sách")
    if value.local_tts_voice not in allowlist.local_tts_voices:
        raise SpeechSettingsError("Giọng local không nằm trong danh sách cho phép")
    if value.attempt_timeout_seconds > allowlist.max_attempt_timeout_seconds:
        raise SpeechSettingsError(f"Timeout tối đa là {allowlist.max_attempt_timeout_seconds:g} giây")
    if value.max_retries > allowlist.max_retries:
        raise SpeechSettingsError(f"Số lần retry tối đa là {allowlist.max_retries}")
    return value


def resolve_chain(order: list[str], mode: Mode) -> list[ProviderInfo]:
    """The providers to try, in order, for one component under one mode.

    ``cloud`` keeps cloud providers only, ``local`` keeps local ones only, ``auto`` keeps both in the admin's
    order. An id the worker does not know is skipped rather than raised, so a setting written by a newer
    release cannot take an older worker down.
    """

    chain = [_BY_ID[provider_id] for provider_id in order if provider_id in _BY_ID]
    if mode == "auto":
        return chain
    return [provider for provider in chain if provider.kind == mode]


def provider(provider_id: str) -> ProviderInfo | None:
    return _BY_ID.get(provider_id)
