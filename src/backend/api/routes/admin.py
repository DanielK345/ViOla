"""Admin-only runtime configuration. Today: which speech providers calls use."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

from src.backend.api.routes.handoffs import _authenticated_user
from src.backend.repositories.persistence.runtime_settings import SettingVersionConflictError
from src.backend.services.speech_settings_service import SpeechSettingsService
from src.voice_agent.config import get_livekit_voice_settings
from src.voice_agent.speech.health import probe_local_service
from src.voice_agent.speech.settings import PROVIDERS, SpeechSettings, SpeechSettingsError

router = APIRouter(prefix="/admin", tags=["admin"])


async def _require_admin(authorization: str | None) -> dict[str, object]:
    user = await _authenticated_user(authorization)
    if user.get("role") != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Chỉ quản trị viên được truy cập")
    return user


def get_speech_service() -> SpeechSettingsService:
    return SpeechSettingsService()


class SpeechSettingsUpdate(BaseModel):
    settings: SpeechSettings
    #: The version the admin was looking at. A different stored version means someone else edited meanwhile.
    expected_version: int = Field(ge=0)


def _catalog(service: SpeechSettingsService) -> dict[str, object]:
    allowlist = service.allowlist
    return {
        "providers": [
            provider.model_dump()
            for component in ("stt", "tts")
            for provider in allowlist.providers_for(component)  # type: ignore[arg-type]
        ],
        "local_enabled": allowlist.local_enabled,
        "local_tts_voices": list(allowlist.local_tts_voices),
        "max_attempt_timeout_seconds": allowlist.max_attempt_timeout_seconds,
        "max_retries": allowlist.max_retries,
    }


@router.get("/runtime-settings/speech")
async def read_speech_settings(authorization: str | None = Header(default=None)) -> dict[str, object]:
    await _require_admin(authorization)
    service = get_speech_service()
    effective = await service.get()
    return {
        "settings": effective.settings.model_dump(mode="json"),
        "version": effective.version,
        "source": effective.source,
        "catalog": _catalog(service),
    }


@router.put("/runtime-settings/speech")
async def write_speech_settings(
    body: SpeechSettingsUpdate, authorization: str | None = Header(default=None)
) -> dict[str, object]:
    admin = await _require_admin(authorization)
    service = get_speech_service()
    try:
        effective = await service.update(
            body.settings, expected_version=body.expected_version, admin_id=str(admin["user_id"])
        )
    except SpeechSettingsError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SettingVersionConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "msg": "Cấu hình đã được người khác thay đổi. Hãy tải lại.",
                "current_version": error.current_version,
            },
        ) from error
    return {
        "settings": effective.settings.model_dump(mode="json"),
        "version": effective.version,
        "source": effective.source,
    }


@router.get("/runtime-settings/speech/history")
async def speech_history(authorization: str | None = Header(default=None)) -> list[dict[str, object]]:
    await _require_admin(authorization)
    return await get_speech_service().history()  # type: ignore[return-value]


@router.get("/speech/health")
async def speech_health(authorization: str | None = Header(default=None)) -> dict[str, object]:
    """Whether the local services are up and have room. Cloud providers have no probe: their health shows up as
    failures on real calls."""

    await _require_admin(authorization)
    allowlist = get_speech_service().allowlist
    stt_status = await probe_local_service(allowlist.local_stt_url, path=allowlist.local_stt_health_path)
    tts_status = await probe_local_service(allowlist.local_tts_url, path=allowlist.local_tts_health_path)
    return {
        "local_enabled": allowlist.local_enabled,
        "speech_configuration_report": get_livekit_voice_settings().speech_configuration_report(),
        "stt_local": stt_status.as_dict(),
        "tts_local": tts_status.as_dict(),
        "known_providers": [provider.id for provider in PROVIDERS],
    }
