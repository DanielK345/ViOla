"""The handoff queue rules, on a real SQL database (no repository mocks)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.backend.db.base import Base
from src.backend.db.models import Handoff
from src.backend.hitl.errors import HandoffConflictError, HandoffNotFoundError
from src.backend.repositories.persistence_repository import PersistenceRepository


@pytest_asyncio.fixture
async def repo(tmp_path: Path) -> AsyncIterator[PersistenceRepository]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'queue.db').as_posix()}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield PersistenceRepository(factory)
    await engine.dispose()


async def add(repo: PersistenceRepository, session_id: str, *, priority: int = 50) -> str:
    record = await repo.create_handoff(
        {"session_id": session_id, "reason": "USER_REQUEST", "summary": "x", "priority": priority, "status": "pending"}
    )
    return str(record["handoff_id"])


async def get(repo: PersistenceRepository, handoff_id: str) -> dict[str, object]:
    record = await repo.get_handoff(handoff_id)
    assert record is not None
    return record


async def outcome(coroutine) -> str:  # type: ignore[no-untyped-def]
    try:
        await coroutine
    except HandoffConflictError as error:
        return error.code
    return "OK"


async def test_two_operators_accepting_the_same_call_leave_exactly_one_winner(repo):
    handoff_id = await add(repo, "ses_1")

    results = await asyncio.gather(
        outcome(repo.accept_handoff(handoff_id, "op_a")),
        outcome(repo.accept_handoff(handoff_id, "op_b")),
    )

    assert sorted(results) == ["ALREADY_TAKEN", "OK"]
    record = await get(repo, handoff_id)
    assert record["status"] == "accepted"
    assert record["operator_id"] in {"op_a", "op_b"}


async def test_many_operators_racing_for_one_call_still_leave_one_winner(repo):
    handoff_id = await add(repo, "ses_1")
    results = await asyncio.gather(*(outcome(repo.accept_handoff(handoff_id, f"op_{n}")) for n in range(8)))
    assert results.count("OK") == 1
    assert results.count("ALREADY_TAKEN") == 7


async def test_one_operator_cannot_hold_two_calls_even_when_accepting_at_once(repo):
    first, second = await add(repo, "ses_1"), await add(repo, "ses_2")

    results = await asyncio.gather(
        outcome(repo.accept_handoff(first, "op_a")),
        outcome(repo.accept_handoff(second, "op_a")),
    )

    assert sorted(results) == ["OK", "SEAT_BUSY"]
    open_for_op = [r for r in await repo.list_queue() if r["operator_id"] == "op_a"]
    assert len(open_for_op) == 1


async def test_seat_busy_is_reported_as_the_operators_own_problem_not_a_colleague(repo):
    first, second = await add(repo, "ses_1"), await add(repo, "ses_2")
    await repo.accept_handoff(first, "op_a")
    with pytest.raises(HandoffConflictError) as caught:
        await repo.accept_handoff(second, "op_a")
    assert caught.value.code == "SEAT_BUSY"
    assert "khác" in caught.value.message
    assert (await get(repo, second))["status"] == "pending"


async def test_accepting_a_missing_call_is_not_found_and_needs_an_operator(repo):
    with pytest.raises(HandoffNotFoundError):
        await repo.accept_handoff("handoff_nope", "op_a")
    handoff_id = await add(repo, "ses_1")
    with pytest.raises(HandoffConflictError) as caught:
        await repo.accept_handoff(handoff_id, None)
    assert caught.value.code == "OPERATOR_REQUIRED"


async def test_a_customer_who_left_frees_the_seat(repo):
    first, second = await add(repo, "ses_1"), await add(repo, "ses_2")
    await repo.accept_handoff(first, "op_a")

    changed = await repo.mark_customer_left(session_id="ses_1")

    assert [r["handoff_id"] for r in changed] == [first]
    held = await get(repo, first)
    assert held["status"] == "accepted"  # the operator can still finish it
    assert held["customer_left_at"] is not None
    assert (await repo.accept_handoff(second, "op_a"))["status"] == "accepted"


async def test_a_customer_who_leaves_while_waiting_closes_the_call(repo):
    handoff_id = await add(repo, "ses_1")

    await repo.mark_customer_left(session_id="ses_1")

    record = await get(repo, handoff_id)
    assert (record["status"], record["resolution_reason"]) == ("failed", "CUSTOMER_LEFT")
    with pytest.raises(HandoffConflictError) as caught:
        await repo.accept_handoff(handoff_id, "op_a")
    assert caught.value.code == "CUSTOMER_LEFT"


async def test_customer_left_is_recorded_once_and_ignores_unknown_sessions(repo):
    handoff_id = await add(repo, "ses_1")
    await repo.accept_handoff(handoff_id, "op_a")
    await repo.mark_customer_left(handoff_id=handoff_id)
    first = (await get(repo, handoff_id))["customer_left_at"]

    assert await repo.mark_customer_left(handoff_id=handoff_id) == []
    assert (await get(repo, handoff_id))["customer_left_at"] == first
    assert await repo.mark_customer_left(session_id="ses_unknown") == []
    with pytest.raises(ValueError):
        await repo.mark_customer_left()


async def test_a_resolved_call_is_history_and_is_left_alone_when_the_customer_leaves(repo):
    handoff_id = await add(repo, "ses_1")
    await repo.accept_handoff(handoff_id, "op_a")
    await repo.resolve_handoff(handoff_id, "op_a", reason="BOOKED", note="  đã đặt  ")

    assert await repo.mark_customer_left(session_id="ses_1") == []
    record = await get(repo, handoff_id)
    assert (record["status"], record["resolution_reason"], record["resolution_note"]) == ("resolved", "BOOKED", "đã đặt")
    assert record["customer_left_at"] is None


async def test_repair_seats_returns_extra_calls_to_the_queue_and_keeps_the_newest(repo):
    older, newer = await add(repo, "ses_1"), await add(repo, "ses_2")
    await repo.accept_handoff(older, "op_a")
    await repo.release_handoff(older, "op_a")
    await repo.accept_handoff(newer, "op_a")
    # Break the invariant the way a race or a manual edit would: a second accepted row for the same seat.
    async with repo.factory() as db, db.begin():
        await db.execute(
            update(Handoff).where(Handoff.id == older).values(status="accepted", operator_id="op_a")
        )

    repaired = await repo.repair_seats()

    assert [r["handoff_id"] for r in repaired] == [older]
    assert (await get(repo, older))["status"] == "pending"
    assert (await get(repo, older))["operator_id"] is None
    assert (await get(repo, newer))["status"] == "accepted"


async def test_repair_seats_is_a_no_op_on_a_healthy_queue_and_never_demotes_a_joined_call(repo):
    one, two = await add(repo, "ses_1"), await add(repo, "ses_2")
    await repo.accept_handoff(one, "op_a")
    assert await repo.repair_seats() == []

    await repo.connect_handoff(one, "op_a")
    async with repo.factory() as db, db.begin():
        await db.execute(update(Handoff).where(Handoff.id == two).values(status="accepted", operator_id="op_a"))
    repaired = await repo.repair_seats()

    assert [r["handoff_id"] for r in repaired] == [two]
    assert (await get(repo, one))["status"] == "connected"


async def test_release_returns_an_accepted_call_but_never_a_joined_or_foreign_one(repo):
    handoff_id = await add(repo, "ses_1")
    await repo.accept_handoff(handoff_id, "op_a")

    with pytest.raises(HandoffConflictError) as foreign:
        await repo.release_handoff(handoff_id, "op_b")
    assert foreign.value.code == "NOT_YOUR_CALL"

    released = await repo.release_handoff(handoff_id, "op_a")
    assert (released["status"], released["operator_id"], released["accepted_at"]) == ("pending", None, None)
    assert (await repo.accept_handoff(handoff_id, "op_b"))["operator_id"] == "op_b"

    await repo.connect_handoff(handoff_id, "op_b")
    with pytest.raises(HandoffConflictError) as joined:
        await repo.release_handoff(handoff_id, "op_b")
    assert joined.value.code == "ALREADY_CONNECTED"

    with pytest.raises(HandoffNotFoundError):
        await repo.release_handoff("handoff_nope", "op_a")


async def test_queue_lists_open_calls_by_priority_then_recent_closed_ones(repo):
    low, high, done = await add(repo, "ses_1", priority=10), await add(repo, "ses_2", priority=90), await add(repo, "ses_3")
    await repo.accept_handoff(done, "op_a")
    await repo.resolve_handoff(done, "op_a")

    ids = [r["handoff_id"] for r in await repo.list_queue()]

    assert ids == [high, low, done]


async def test_a_customer_can_withdraw_a_call_nobody_has_taken(repo):
    handoff_id = await add(repo, "ses_1")

    changed = await repo.cancel_waiting_handoff(session_id="ses_1", note="CUSTOMER_RESUMED_ASSISTANT")

    assert [record["handoff_id"] for record in changed] == [handoff_id]
    record = await get(repo, handoff_id)
    assert record["status"] == "failed"
    assert record["resolution_reason"] == "OTHER"
    assert record["resolution_note"] == "CUSTOMER_RESUMED_ASSISTANT"
    assert record["customer_left_at"] is None, "the customer did not leave, so that must not be recorded"


async def test_a_call_an_operator_has_accepted_cannot_be_withdrawn(repo):
    handoff_id = await add(repo, "ses_1")
    await repo.accept_handoff(handoff_id, "op_a")

    assert await repo.cancel_waiting_handoff(session_id="ses_1", note="CUSTOMER_RESUMED_ASSISTANT") == []

    record = await get(repo, handoff_id)
    assert record["status"] == "accepted"
    assert record["operator_id"] == "op_a"


async def test_withdrawing_twice_or_for_an_unknown_session_changes_nothing(repo):
    await add(repo, "ses_1")
    assert await repo.cancel_waiting_handoff(session_id="ses_1", note="x")
    assert await repo.cancel_waiting_handoff(session_id="ses_1", note="x") == []
    assert await repo.cancel_waiting_handoff(session_id="ses_unknown", note="x") == []


async def test_an_operator_accepting_after_the_withdrawal_is_refused(repo):
    handoff_id = await add(repo, "ses_1")
    await repo.cancel_waiting_handoff(session_id="ses_1", note="x")

    assert await outcome(repo.accept_handoff(handoff_id, "op_a")) != "OK"
