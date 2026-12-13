from __future__ import annotations

import asyncio
import json

import pytest

from src.backend.hitl.hub import MAX_PENDING, HitlHub, PresenceChanged, QueueChanged
from src.backend.hitl.stream import encode_event, stream_events


def entry(handoff_id: str, status: str = "pending") -> dict[str, object]:
    return {"handoff_id": handoff_id, "status": status}


def test_every_console_sees_every_queue_change():
    hub = HitlHub()
    first, second = hub.subscribe("op_a"), hub.subscribe("op_b")
    first.supersede()
    second.supersede()

    hub.publish_queue(entry("h1"))

    for subscription in (first, second):
        event = subscription.events.get_nowait()
        assert isinstance(event, QueueChanged) and event.entry["handoff_id"] == "h1"


def test_a_console_that_overflows_is_marked_stale_instead_of_losing_updates_silently():
    hub = HitlHub()
    slow = hub.subscribe("op_a")
    slow.supersede()

    for number in range(MAX_PENDING + 5):
        hub.publish_queue(entry(f"h{number}"))

    assert slow.take_stale() is True
    assert slow.take_stale() is False
    assert slow.supersede() == MAX_PENDING


def test_one_slow_console_does_not_hold_up_the_others():
    hub = HitlHub()
    slow, fast = hub.subscribe("op_a"), hub.subscribe("op_b")
    slow.supersede()
    fast.supersede()
    for number in range(MAX_PENDING + 1):
        hub.publish_queue(entry(f"h{number}"))
        fast.events.get_nowait()

    assert slow.stale is True
    assert fast.stale is False


def test_availability_counts_people_not_sockets_and_excludes_those_on_break():
    hub = HitlHub()
    tab_one, tab_two, other = hub.subscribe("op_a"), hub.subscribe("op_a"), hub.subscribe("op_b")
    assert hub.availability() == {"operators_on_duty": 2, "operators_available": 2, "operators_on_break": 0}

    hub.set_break("op_a", True)
    assert hub.availability() == {"operators_on_duty": 2, "operators_available": 1, "operators_on_break": 1}
    assert hub.is_on_break("op_a")

    hub.unsubscribe(tab_one)
    assert hub.is_on_break("op_a")  # still has a tab open
    hub.unsubscribe(tab_two)
    assert not hub.is_on_break("op_a")  # a break does not outlive the console
    hub.unsubscribe(other)
    assert hub.availability()["operators_on_duty"] == 0


def test_presence_changes_are_announced_to_every_console():
    hub = HitlHub()
    watcher = hub.subscribe("op_a")
    watcher.supersede()

    hub.set_break("op_a", True)

    assert isinstance(watcher.events.get_nowait(), PresenceChanged)


class FakeService:
    def __init__(self, entries: list[dict[str, object]]) -> None:
        self.entries = entries
        self.reads = 0

    async def list_queue_durable(self, *, closed_limit: int = 20):  # type: ignore[no-untyped-def]
        self.reads += 1
        return list(self.entries)


async def collect(generator, count: int) -> list[str]:  # type: ignore[no-untyped-def]
    return [await asyncio.wait_for(generator.__anext__(), timeout=2) for _ in range(count)]


def never_disconnected():  # type: ignore[no-untyped-def]
    async def check() -> bool:
        return False

    return check


def parse(chunk: str) -> tuple[str, dict[str, object]]:
    name_line, data_line, _ = chunk.split("\n", 2)
    return name_line.removeprefix("event: "), json.loads(data_line.removeprefix("data: "))


async def test_stream_opens_with_a_full_snapshot_then_sends_deltas():
    hub = HitlHub()
    service = FakeService([entry("h1")])
    stream = stream_events(hub, service, "op_a", never_disconnected(), heartbeat=0.05)  # type: ignore[arg-type]

    name, data = parse(await stream.__anext__())
    assert name == "snapshot"
    assert data["entries"] == [entry("h1")]
    assert data["me"] == {"operator_id": "op_a", "on_break": False}
    assert data["availability"]["operators_on_duty"] == 1

    hub.publish_queue(entry("h2", "accepted"))
    chunks = await collect(stream, 2)
    names = [parse(c)[0] for c in chunks if not c.startswith(":")]
    assert "queue.updated" in names
    await stream.aclose()


async def test_stream_resends_a_snapshot_to_a_console_that_fell_behind_and_drops_the_stale_backlog():
    hub = HitlHub()
    service = FakeService([entry("fresh")])
    stream = stream_events(hub, service, "op_a", never_disconnected(), heartbeat=5)  # type: ignore[arg-type]
    await stream.__anext__()
    for number in range(MAX_PENDING + 3):
        hub.publish_queue(entry(f"old{number}"))

    name, data = parse(await stream.__anext__())

    assert name == "snapshot"
    assert data["entries"] == [entry("fresh")]
    assert service.reads == 2
    await stream.aclose()


async def test_stream_sends_heartbeats_when_idle_and_unsubscribes_on_close():
    hub = HitlHub()
    stream = stream_events(hub, FakeService([]), "op_a", never_disconnected(), heartbeat=0.02)  # type: ignore[arg-type]
    await stream.__anext__()
    assert parse(await stream.__anext__())[0] == "presence"  # the console's own arrival
    assert hub.operators_on_duty == 1

    assert (await stream.__anext__()).startswith(": ping")
    await stream.aclose()

    assert hub.operators_on_duty == 0


async def test_stream_ends_when_the_client_goes_away():
    hub = HitlHub()
    calls = {"n": 0}

    async def disconnected() -> bool:
        calls["n"] += 1
        return calls["n"] > 1

    stream = stream_events(hub, FakeService([]), "op_a", disconnected, heartbeat=0.02)  # type: ignore[arg-type]
    await stream.__anext__()
    await stream.__anext__()  # presence
    with pytest.raises(StopAsyncIteration):
        await stream.__anext__()
    assert hub.operators_on_duty == 0


def test_events_are_json_even_with_datetimes_and_vietnamese():
    from datetime import UTC, datetime

    chunk = encode_event("queue.updated", {"at": datetime(2026, 12, 12, tzinfo=UTC), "text": "đón tôi"})
    assert chunk.startswith("event: queue.updated\ndata: ")
    assert "đón tôi" in chunk and chunk.endswith("\n\n")
