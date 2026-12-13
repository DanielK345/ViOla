"""Operator-facing handoff routes on a real SQL database, with the identity lookup replaced."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.backend.api.routes import handoffs as handoff_routes
from src.backend.controllers.handoff_controller import HandoffController
from src.backend.db.base import Base
from src.backend.hitl.hub import HitlHub, QueueChanged
from src.backend.repositories.persistence_repository import PersistenceRepository
from src.backend.services.handoff_service import HandoffService

USERS = {
    "tok_a": {"user_id": "op_a", "role": "OPERATOR"},
    "tok_b": {"user_id": "op_b", "role": "OPERATOR"},
    "tok_admin": {"user_id": "admin_1", "role": "ADMIN"},
    "tok_customer": {"user_id": "cust_1", "role": "CUSTOMER"},
}


def bearer(name: str) -> dict[str, str]:
    return {"Authorization": f"Bearer tok_{name}"}


@pytest_asyncio.fixture
async def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'routes.db').as_posix()}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    repo = PersistenceRepository(async_sessionmaker(engine, expire_on_commit=False))
    hub = HitlHub()
    service = HandoffService(persistence=repo, hub=hub)

    async def user_for_token(token: str):  # type: ignore[no-untyped-def]
        return USERS.get(token)

    monkeypatch.setattr(handoff_routes, "controller", HandoffController(service))
    monkeypatch.setattr(handoff_routes.auth_service, "get_user_for_token_durable", user_for_token)
    monkeypatch.setattr("src.backend.api.routes.hitl.get_hub", lambda: hub)
    monkeypatch.setattr("src.backend.api.routes.hitl.HandoffService", lambda: service)
    yield service, hub
    await engine.dispose()


async def make(service: HandoffService, session_id: str) -> str:
    record = await service.create_handoff_durable(
        {"session_id": session_id, "reason": "x", "reason_code": "USER_REQUEST", "summary": "x", "priority": 60}
    )
    return str(record["handoff_id"])


async def test_two_operators_accepting_over_http_leave_one_winner_and_a_readable_reason(client, world):
    service, _ = world
    handoff_id = await make(service, "ses_1")

    first, second = await asyncio.gather(
        client.post(f"/api/v1/handoffs/{handoff_id}/accept", headers=bearer("a")),
        client.post(f"/api/v1/handoffs/{handoff_id}/accept", headers=bearer("b")),
    )

    assert sorted([first.status_code, second.status_code]) == [200, 409]
    loser = first if first.status_code == 409 else second
    assert "tổng đài viên khác" in loser.json()["detail"]["msg"]
    assert loser.json()["detail"]["error"] == "ALREADY_TAKEN"


async def test_an_operator_with_a_call_in_hand_cannot_take_a_second(client, world):
    service, _ = world
    one, two = await make(service, "ses_1"), await make(service, "ses_2")
    assert (await client.post(f"/api/v1/handoffs/{one}/accept", headers=bearer("a"))).status_code == 200

    response = await client.post(f"/api/v1/handoffs/{two}/accept", headers=bearer("a"))

    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "SEAT_BUSY"


async def test_release_puts_the_call_back_for_a_colleague(client, world):
    service, _ = world
    handoff_id = await make(service, "ses_1")
    await client.post(f"/api/v1/handoffs/{handoff_id}/accept", headers=bearer("a"))

    assert (await client.post(f"/api/v1/handoffs/{handoff_id}/release", headers=bearer("b"))).status_code == 409
    released = await client.post(f"/api/v1/handoffs/{handoff_id}/release", headers=bearer("a"))

    assert released.status_code == 200 and released.json()["status"] == "pending"
    assert (await client.post(f"/api/v1/handoffs/{handoff_id}/accept", headers=bearer("b"))).status_code == 200


async def test_customer_leaving_frees_the_seat_for_the_next_call(client, world):
    service, _ = world
    one, two = await make(service, "ses_1"), await make(service, "ses_2")
    await client.post(f"/api/v1/handoffs/{one}/accept", headers=bearer("a"))

    assert (await client.post(f"/api/v1/handoffs/{one}/customer-left", headers=bearer("b"))).status_code == 403
    left = await client.post(f"/api/v1/handoffs/{one}/customer-left", headers=bearer("a"))

    assert left.status_code == 200
    assert left.json()[0]["customer_left_at"] is not None
    assert (await client.post(f"/api/v1/handoffs/{two}/accept", headers=bearer("a"))).status_code == 200


async def test_resolve_records_why_and_redacts_a_phone_number_typed_in_the_note(client, world):
    service, _ = world
    handoff_id = await make(service, "ses_1")
    await client.post(f"/api/v1/handoffs/{handoff_id}/accept", headers=bearer("a"))

    response = await client.post(
        f"/api/v1/handoffs/{handoff_id}/resolve",
        headers=bearer("a"),
        json={"reason": "BOOKED", "note": "đã đặt giúp khách 0912345678"},
    )

    body = response.json()
    assert response.status_code == 200
    assert (body["status"], body["resolution_reason"]) == ("resolved", "BOOKED")
    assert "0912345678" not in body["resolution_note"]


async def test_resolve_still_works_with_no_body_and_rejects_an_unknown_reason(client, world):
    service, _ = world
    handoff_id = await make(service, "ses_1")
    await client.post(f"/api/v1/handoffs/{handoff_id}/accept", headers=bearer("a"))

    bad = await client.post(f"/api/v1/handoffs/{handoff_id}/resolve", headers=bearer("a"), json={"reason": "WHATEVER"})
    assert bad.status_code == 422
    assert (await client.post(f"/api/v1/handoffs/{handoff_id}/resolve", headers=bearer("a"))).status_code == 200


async def test_customers_cannot_work_the_queue(client, world):
    service, _ = world
    handoff_id = await make(service, "ses_1")
    for action in ("accept", "release", "customer-left"):
        response = await client.post(f"/api/v1/handoffs/{handoff_id}/{action}", headers=bearer("customer"))
        assert response.status_code == 403, (action, response.status_code, response.text)
    assert (await client.get("/api/v1/hitl/queue", headers=bearer("customer"))).status_code == 403
    assert (await client.get("/api/v1/hitl/queue")).status_code == 401


async def test_every_change_is_pushed_to_connected_consoles(client, world):
    service, hub = world
    watcher = hub.subscribe("op_watch")
    watcher.supersede()
    handoff_id = await make(service, "ses_1")
    await client.post(f"/api/v1/handoffs/{handoff_id}/accept", headers=bearer("a"))
    await client.post(f"/api/v1/handoffs/{handoff_id}/customer-left", headers=bearer("a"))

    seen = []
    while not watcher.events.empty():
        event = watcher.events.get_nowait()
        if isinstance(event, QueueChanged):
            seen.append((event.entry["status"], event.entry.get("customer_left_at") is not None))

    assert seen == [("pending", False), ("accepted", False), ("accepted", True)]


async def test_queue_snapshot_carries_open_calls_presence_and_my_break_state(client, world):
    service, hub = world
    handoff_id = await make(service, "ses_1")
    hub.subscribe("op_a")

    assert (await client.post("/api/v1/hitl/break", headers=bearer("a"), json={"on_break": True})).json()["on_break"] is True
    body = (await client.get("/api/v1/hitl/queue", headers=bearer("a"))).json()

    assert [entry["handoff_id"] for entry in body["entries"]] == [handoff_id]
    assert body["me"] == {"operator_id": "op_a", "on_break": True}
    assert body["availability"]["operators_available"] == 0


async def test_any_signed_in_user_can_ask_whether_anyone_is_on_duty(client, world):
    _, hub = world
    hub.subscribe("op_a")

    assert (await client.get("/api/v1/hitl/availability", headers=bearer("customer"))).json()["operators_on_duty"] == 1
    assert (await client.get("/api/v1/hitl/availability")).status_code == 401
