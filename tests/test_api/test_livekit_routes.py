import pytest

from src.backend.services.livekit_service import (
    LiveKitConnectionDetails,
    get_livekit_token_service,
)
from src.main import app


class FakeLiveKitTokenService:
    agent_name = "alosm-voice"

    def issue_for_user(
        self,
        *,
        user_id: str,
        app_session_id: str,
        call_instance_id: str,
    ) -> LiveKitConnectionDetails:
        assert user_id
        assert app_session_id
        assert call_instance_id
        return LiveKitConnectionDetails(
            server_url="wss://alosm.test.livekit.cloud",
            participant_token="signed-test-token",
        )


async def get_fake_livekit_token_service() -> FakeLiveKitTokenService:
    return FakeLiveKitTokenService()


@pytest.fixture
def livekit_service_override():
    app.dependency_overrides[get_livekit_token_service] = get_fake_livekit_token_service
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_livekit_token_service, None)


@pytest.mark.asyncio
async def test_livekit_token_requires_authentication(client, livekit_service_override) -> None:
    response = await client.post("/api/v1/livekit/token", json={"agent_name": "alosm-voice"})

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_livekit_token_returns_standard_endpoint_contract(client, livekit_service_override) -> None:
    login = await client.post(
        "/api/v1/auth/login",
        json={"phone": "0901234567", "password": "Password123!"},
    )
    token = login.json()["access_token"]

    response = await client.post(
        "/api/v1/livekit/token",
        json={
            "agent_name": "alosm-voice",
            "participant_attributes": {"alosm.call_id": "11111111-1111-4111-8111-111111111111"},
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201
    assert response.json() == {
        "server_url": "wss://alosm.test.livekit.cloud",
        "participant_token": "signed-test-token",
    }


@pytest.mark.asyncio
async def test_livekit_token_rejects_client_controlled_identity(client, livekit_service_override) -> None:
    login = await client.post(
        "/api/v1/auth/login",
        json={"phone": "0901234567", "password": "Password123!"},
    )
    token = login.json()["access_token"]

    response = await client.post(
        "/api/v1/livekit/token",
        json={
            "agent_name": "alosm-voice",
            "participant_identity": "admin",
            "participant_attributes": {"alosm.call_id": "11111111-1111-4111-8111-111111111111"},
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_livekit_token_rejects_unconfigured_agent(client, livekit_service_override) -> None:
    login = await client.post(
        "/api/v1/auth/login",
        json={"phone": "0901234567", "password": "Password123!"},
    )
    token = login.json()["access_token"]

    response = await client.post(
        "/api/v1/livekit/token",
        json={
            "agent_name": "attacker-agent",
            "participant_attributes": {"alosm.call_id": "11111111-1111-4111-8111-111111111111"},
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_livekit_token_requires_valid_call_instance(client, livekit_service_override) -> None:
    login = await client.post(
        "/api/v1/auth/login",
        json={"phone": "0901234567", "password": "Password123!"},
    )
    token = login.json()["access_token"]

    missing = await client.post(
        "/api/v1/livekit/token",
        json={"agent_name": "alosm-voice"},
        headers={"Authorization": f"Bearer {token}"},
    )
    malformed = await client.post(
        "/api/v1/livekit/token",
        json={"participant_attributes": {"alosm.call_id": "not-a-uuid"}},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert missing.status_code == 400
    assert malformed.status_code == 400


@pytest.mark.asyncio
async def test_livekit_token_rejects_ended_application_session(client, livekit_service_override) -> None:
    login = await client.post(
        "/api/v1/auth/login",
        json={"phone": "0901234567", "password": "Password123!"},
    )
    token = login.json()["access_token"]
    session_id = login.json()["session_id"]
    await client.post(
        f"/api/v1/sessions/{session_id}/end",
        json={"reason": "USER_ENDED"},
        headers={"Authorization": f"Bearer {token}"},
    )

    response = await client.post(
        "/api/v1/livekit/token",
        json={
            "agent_name": "alosm-voice",
            "participant_attributes": {"alosm.call_id": "11111111-1111-4111-8111-111111111111"},
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 409
    assert "đã kết thúc" in response.json()["detail"]


class FakeOperatorTokenService(FakeLiveKitTokenService):
    def issue_for_operator(self, *, operator_id: str, handoff_id: str, room_name: str) -> LiveKitConnectionDetails:
        assert operator_id == "op-1"
        assert room_name == "room-1"
        return LiveKitConnectionDetails(
            server_url="wss://alosm.test.livekit.cloud",
            participant_token="operator-test-token",
        )


@pytest.fixture
def operator_handoff(monkeypatch):
    """Patch auth and handoff lookups so each test only chooses the handoff state."""
    from src.backend.api.routes import livekit as routes

    state = {"status": "accepted", "operator_id": "op-1", "room_name": "room-1"}

    async def fake_user(_token: str) -> dict[str, object]:
        return {"user_id": "op-1", "role": "OPERATOR"}

    async def fake_handoff(_handoff_id: str) -> dict[str, object]:
        return dict(state)

    monkeypatch.setattr(routes.auth_service, "get_user_for_token_durable", fake_user)
    monkeypatch.setattr(routes.handoff_service, "get_handoff_durable", fake_handoff)

    async def fake_service() -> FakeOperatorTokenService:
        return FakeOperatorTokenService()

    app.dependency_overrides[get_livekit_token_service] = fake_service
    try:
        yield state
    finally:
        app.dependency_overrides.pop(get_livekit_token_service, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["accepted", "connected"])
async def test_operator_can_get_and_renew_token_while_handoff_is_live(client, operator_handoff, status) -> None:
    """A dropped operator must be able to rejoin after the handoff moved to ``connected``."""
    operator_handoff["status"] = status

    response = await client.post(
        "/api/v1/livekit/operator-token",
        json={"handoff_id": "h-1"},
        headers={"Authorization": "Bearer operator"},
    )

    assert response.status_code == 201
    assert response.json()["participant_token"] == "operator-test-token"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["waiting", "resolved", "cancelled"])
async def test_operator_token_refused_when_handoff_is_not_live(client, operator_handoff, status) -> None:
    operator_handoff["status"] = status

    response = await client.post(
        "/api/v1/livekit/operator-token",
        json={"handoff_id": "h-1"},
        headers={"Authorization": "Bearer operator"},
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_operator_token_refused_for_another_operators_handoff(client, operator_handoff) -> None:
    operator_handoff["operator_id"] = "op-2"

    response = await client.post(
        "/api/v1/livekit/operator-token",
        json={"handoff_id": "h-1"},
        headers={"Authorization": "Bearer operator"},
    )

    assert response.status_code == 409
