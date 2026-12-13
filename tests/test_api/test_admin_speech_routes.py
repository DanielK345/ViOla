"""Admin speech settings over HTTP, on a real SQL database: roles, allowlist, versions and audit."""

from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.backend.api.routes import admin as admin_routes
from src.backend.api.routes import handoffs as handoff_routes
from src.backend.db.base import Base
from src.backend.repositories.persistence_repository import PersistenceRepository
from src.backend.services.speech_settings_service import SpeechSettingsService
from src.voice_agent.speech.settings import SpeechAllowlist

USERS = {
    "tok_admin": {"user_id": "admin_1", "role": "ADMIN"},
    "tok_op": {"user_id": "op_a", "role": "OPERATOR"},
    "tok_customer": {"user_id": "cust_1", "role": "CUSTOMER"},
}
URL = "/api/v1/admin/runtime-settings/speech"


def bearer(name: str) -> dict[str, str]:
    return {"Authorization": f"Bearer tok_{name}"}


@pytest_asyncio.fixture
async def service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'admin.db').as_posix()}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    repo = PersistenceRepository(async_sessionmaker(engine, expire_on_commit=False))
    svc = SpeechSettingsService(repo, SpeechAllowlist(local_enabled=True))

    async def user_for_token(token: str):  # type: ignore[no-untyped-def]
        return USERS.get(token)

    monkeypatch.setattr(admin_routes, "get_speech_service", lambda: svc)
    monkeypatch.setattr(handoff_routes.auth_service, "get_user_for_token_durable", user_for_token)
    yield svc
    await engine.dispose()


def body(version: int, **settings: object) -> dict[str, object]:
    return {"expected_version": version, "settings": settings}


async def test_only_an_admin_may_read_or_write(client, service):
    for who in ("op", "customer"):
        assert (await client.get(URL, headers=bearer(who))).status_code == 403
        assert (await client.put(URL, headers=bearer(who), json=body(0))).status_code == 403
    assert (await client.get(URL)).status_code == 401


async def test_a_fresh_install_reports_defaults_at_version_zero(client, service):
    response = await client.get(URL, headers=bearer("admin"))

    assert response.status_code == 200
    data = response.json()
    assert data["version"] == 0 and data["source"] == "default"
    assert data["settings"]["stt_mode"] == "auto"
    assert "vieneu" in {provider["id"] for provider in data["catalog"]["providers"]}


async def test_a_valid_change_is_stored_versioned_and_audited(client, service):
    saved = await client.put(URL, headers=bearer("admin"), json=body(0, stt_mode="local", tts_mode="cloud"))
    assert saved.status_code == 200 and saved.json()["version"] == 1

    again = (await client.get(URL, headers=bearer("admin"))).json()
    assert again["settings"]["stt_mode"] == "local" and again["source"] == "database"

    history = (await client.get(f"{URL}/history", headers=bearer("admin"))).json()
    assert [(row["version"], row["updated_by"]) for row in history] == [(1, "admin_1")]
    assert history[0]["new_value"]["stt_mode"] == "local"


async def test_a_stale_version_is_a_conflict_and_changes_nothing(client, service):
    await client.put(URL, headers=bearer("admin"), json=body(0, stt_mode="local"))

    stale = await client.put(URL, headers=bearer("admin"), json=body(0, stt_mode="cloud"))

    assert stale.status_code == 409
    assert stale.json()["detail"]["current_version"] == 1
    assert (await client.get(URL, headers=bearer("admin"))).json()["settings"]["stt_mode"] == "local"


@pytest.mark.parametrize(
    "settings",
    [
        {"stt_order": ["https://evil.example/stt"]},
        {"local_tts_voice": "Giọng nhân bản"},
        {"attempt_timeout_seconds": 9999},
        {"tts_mode": "local", "tts_order": ["google-gemini-tts"]},
    ],
)
async def test_values_outside_the_allowlist_are_refused_and_not_stored(client, service, settings):
    response = await client.put(URL, headers=bearer("admin"), json=body(0, **settings))

    assert response.status_code == 422
    assert (await client.get(URL, headers=bearer("admin"))).json()["version"] == 0


async def test_extra_fields_such_as_a_url_are_rejected_by_the_schema(client, service):
    response = await client.put(URL, headers=bearer("admin"), json=body(0, base_url="http://169.254.169.254/"))
    assert response.status_code == 422


async def test_a_stored_value_that_no_longer_validates_falls_back_to_defaults(service):
    await service.update(local_stt_settings(), expected_version=0, admin_id="admin_1")
    # The environment later turns local speech off: the stored value is now outside the allowlist.
    shrunk = SpeechSettingsService(service.persistence, SpeechAllowlist(local_enabled=False))

    effective = await shrunk.get()

    assert effective.source == "fallback" and effective.settings.stt_mode == "auto"


def local_stt_settings():  # type: ignore[no-untyped-def]
    from src.voice_agent.speech.settings import SpeechSettings

    return SpeechSettings(stt_mode="local")


async def test_the_worker_keeps_working_when_the_database_is_down(tmp_path):
    class Broken:
        async def get_runtime_setting(self, key):  # type: ignore[no-untyped-def]
            raise ConnectionError("db down")

    effective = await SpeechSettingsService(Broken(), SpeechAllowlist()).get()  # type: ignore[arg-type]

    assert effective.source == "fallback" and effective.version == 0


async def test_the_worker_cache_serves_repeat_reads_until_the_ttl_passes(service):
    now = [0.0]
    service._clock = lambda: now[0]
    first = await service.get(use_cache=True)
    await service.update(local_stt_settings(), expected_version=0, admin_id="admin_1")
    now[0] = 5.0
    assert (await service.get(use_cache=True)).settings.stt_mode == "local"  # update refreshed the cache

    other = SpeechSettingsService(service.persistence, SpeechAllowlist(local_enabled=True), clock=lambda: now[0])
    assert (await other.get(use_cache=True)).settings.stt_mode == "local"
    await service.update(local_stt_settings().model_copy(update={"stt_mode": "cloud"}), expected_version=1, admin_id="admin_1")
    assert (await other.get(use_cache=True)).settings.stt_mode == "local"  # still cached
    now[0] = 100.0
    assert (await other.get(use_cache=True)).settings.stt_mode == "cloud"
    assert first.version == 0
