"""Local setup must never overwrite a developer's secrets or promote an existing account."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from dotenv import dotenv_values

from scripts import init_dev_env, seed_dev


def test_env_creates_unique_secrets_once(tmp_path, monkeypatch, capsys):
    sample = Path(".env.example").read_text(encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    Path(".env.example").write_text(sample, encoding="utf-8")
    init_dev_env.main()
    env = dotenv_values(".env")
    values = {env[key] for key in init_dev_env.GENERATED}
    assert len(values) == len(init_dev_env.GENERATED)
    output = capsys.readouterr().out
    assert all(value and len(value) >= 32 and value not in output for value in values)
    init_dev_env.main()
    assert dotenv_values(".env") == env


@pytest.mark.asyncio
@pytest.mark.parametrize("app_env", ["production", "test"])
async def test_seed_requires_development(monkeypatch, app_env):
    monkeypatch.setattr(seed_dev, "get_settings", lambda: SimpleNamespace(app_env=app_env))
    with pytest.raises(SystemExit, match="development"):
        await seed_dev.seed()


@pytest.mark.asyncio
async def test_seed_checks_roles_before_creating_accounts(monkeypatch):
    repo = AsyncMock()
    repo.user_by_phone.side_effect = [None, {"role": "OPERATOR"}, {"role": "CUSTOMER"}]
    monkeypatch.setattr(seed_dev, "PersistenceRepository", lambda: repo)
    monkeypatch.setattr(seed_dev, "get_settings", lambda: SimpleNamespace(app_env="development"))
    monkeypatch.setenv("DEMO_USER_PASSWORD", "temporary-password")
    with pytest.raises(SystemExit, match="Role conflict"):
        await seed_dev.seed()
    repo.create_user.assert_not_awaited()
