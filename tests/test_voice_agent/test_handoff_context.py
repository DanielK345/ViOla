"""What an operator inherits from the engine, and what happens when the customer hangs up."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from src.voice_agent.agent_tools.handoff import HandoffToolsMixin
from src.voice_agent.lifecycle.customer_presence import register_customer_presence
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.tools.handoffs import HandoffToolsService
from tests.test_voice_agent.test_booking_core import _Agent, _runtime, _until_quoted
from tests.test_voice_agent.test_handoff import FakeHandoffService


def _userdata() -> AloSMSessionData:
    return AloSMSessionData(
        app_session_id="session-1", call_id="call-1", user_id="user-1", participant_identity="customer-1"
    )


async def test_only_the_snapshot_and_transcript_keys_reach_the_handoff_payload() -> None:
    fake = FakeHandoffService()
    extra = {"snapshot": {"status": "QUOTED"}, "transcript": [{"role": "customer", "text": "xin chào"}], "evil": 1}

    await HandoffToolsService(fake).create(_userdata(), reason="Khách yêu cầu", extra_context=extra)

    context = fake.payload["context_snapshot"]  # type: ignore[index]
    assert context["snapshot"] == {"status": "QUOTED"}
    assert context["transcript"][0]["text"] == "xin chào"
    assert "evil" not in context


async def test_a_handoff_without_extra_context_keeps_the_legacy_payload() -> None:
    fake = FakeHandoffService()

    await HandoffToolsService(fake).create(_userdata(), reason="Khách yêu cầu")

    assert "snapshot" not in fake.payload["context_snapshot"]  # type: ignore[index]


async def test_the_engine_hands_the_operator_its_latest_snapshot_and_the_final_turns() -> None:
    runtime = _runtime()
    await _until_quoted(runtime)

    context = runtime.handoff_context(session_id="session-1")

    snapshot = context["snapshot"]
    assert snapshot["status"] == "AWAITING_CONFIRMATION"  # type: ignore[index]
    assert snapshot["session_id"] == "session-1"  # type: ignore[index]
    transcript = context["transcript"]
    assert transcript and {entry["role"] for entry in transcript} <= {"agent", "customer"}  # type: ignore[union-attr]
    assert any(entry["text"] for entry in transcript)  # type: ignore[union-attr]


async def test_agent_context_exists_only_while_the_engine_drives_the_call() -> None:
    driving = _Agent(lambda _: _runtime())
    shadow = _Agent(lambda _: _runtime("shadow"))
    legacy = _Agent(None)

    assert driving.handoff_context() is not None
    assert driving.handoff_context()["snapshot"]["session_id"] == "s"  # type: ignore[index]
    assert shadow.handoff_context() is None
    assert legacy.handoff_context() is None


class _Handoffs(HandoffToolsMixin):
    def __init__(self, provider: Any, service: Any) -> None:
        self._session_data = _userdata()
        self._handoffs = service
        if provider is not None:
            self.handoff_context = provider


class _RecordingService:
    def __init__(self) -> None:
        self.extra: list[Any] = []

    async def create(self, userdata: Any, *, reason: str, room_name: str | None = None, extra_context: Any = None):
        self.extra.append(extra_context)
        return {"handoff_id": "h-1", "status": "pending"}


def test_a_failing_context_provider_never_blocks_the_handoff() -> None:
    def boom() -> dict[str, object]:
        raise RuntimeError("engine down")

    assert _Handoffs(boom, _RecordingService())._handoff_extra_context() is None
    assert _Handoffs(None, _RecordingService())._handoff_extra_context() is None
    assert _Handoffs(lambda: {"snapshot": {}}, _RecordingService())._handoff_extra_context() == {"snapshot": {}}


class _Room:
    def __init__(self) -> None:
        self.handlers: dict[str, Any] = {}

    def on(self, event: str, handler: Any) -> None:
        self.handlers[event] = handler


class _Presence:
    def __init__(self) -> None:
        self.left: list[str] = []
        self.fail = False

    async def mark_customer_left_durable(self, *, session_id: str) -> None:
        if self.fail:
            raise RuntimeError("db down")
        self.left.append(session_id)


def _session() -> tuple[Any, _Room]:
    room = _Room()
    return SimpleNamespace(userdata=_userdata(), room_io=SimpleNamespace(room=room)), room


async def test_the_customer_leaving_closes_their_handoff_but_an_operator_leaving_does_not() -> None:
    session, room = _session()
    service = _Presence()
    drain = register_customer_presence(session, service=service)  # type: ignore[arg-type]

    room.handlers["participant_disconnected"](SimpleNamespace(identity="operator-9"))
    await drain()
    assert service.left == []

    room.handlers["participant_disconnected"](SimpleNamespace(identity="customer-1"))
    await drain()
    assert service.left == ["session-1"]


async def test_a_database_error_while_recording_the_departure_is_swallowed() -> None:
    session, room = _session()
    service = _Presence()
    service.fail = True
    drain = register_customer_presence(session, service=service)  # type: ignore[arg-type]

    room.handlers["participant_disconnected"](SimpleNamespace(identity="customer-1"))
    await asyncio.wait_for(drain(), timeout=2)

    assert service.left == []


@pytest.mark.parametrize("identity", [None, ""])
async def test_a_participant_without_identity_is_ignored(identity: str | None) -> None:
    session, room = _session()
    service = _Presence()
    drain = register_customer_presence(session, service=service)  # type: ignore[arg-type]

    room.handlers["participant_disconnected"](SimpleNamespace(identity=identity))
    await drain()

    assert service.left == []


class _Queue:
    def __init__(self, *, released: bool = True) -> None:
        self.released = released
        self.cancelled: list[str] = []

    async def cancel_waiting(self, session_id: str) -> bool:
        self.cancelled.append(session_id)
        return self.released


class _Store:
    def __init__(self) -> None:
        self.saved = 0

    async def save(self, data: Any) -> None:
        self.saved += 1


def _waiting_agent(queue: _Queue, *, status: str = "pending") -> tuple[Any, list[int]]:
    from src.voice_agent.session_data import HandoffState

    agent = _Handoffs(None, queue)
    agent._handoff_wait_started = False  # type: ignore[attr-defined]
    agent._state_store = _Store()  # type: ignore[attr-defined]
    agent.session = object()  # type: ignore[attr-defined]
    agent._session_data.handoff = HandoffState(handoff_id="h-1", status=status, reason_code="USER_REQUEST")  # type: ignore[union-attr]
    agent._session_data.handoff_requested = True  # type: ignore[union-attr]
    published: list[int] = []
    return agent, published


async def test_coming_back_clears_the_wait_and_republishes(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.voice_agent.agent_tools.handoff as module

    published: list[int] = []

    async def publish(_session: Any) -> None:
        published.append(1)

    monkeypatch.setattr(module, "publish_booking_state", publish)
    queue = _Queue()
    agent, _ = _waiting_agent(queue)

    assert await agent._cancel_handoff() is True

    data = agent._session_data
    assert queue.cancelled == ["session-1"]
    assert data.handoff is None and data.handoff_requested is False
    assert agent._state_store.saved == 1 and published == [1]


@pytest.mark.parametrize("status", ["accepted", "connected"])
async def test_an_operator_who_has_the_call_is_never_taken_off_it(
    monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    import src.voice_agent.agent_tools.handoff as module

    async def publish(_session: Any) -> None: ...

    monkeypatch.setattr(module, "publish_booking_state", publish)
    queue = _Queue()
    agent, _ = _waiting_agent(queue, status=status)

    assert await agent._cancel_handoff() is False
    assert queue.cancelled == [] and agent._session_data.handoff is not None


async def test_when_the_queue_says_too_late_the_wait_stays(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.voice_agent.agent_tools.handoff as module

    async def publish(_session: Any) -> None: ...

    monkeypatch.setattr(module, "publish_booking_state", publish)
    agent, _ = _waiting_agent(_Queue(released=False))

    assert await agent._cancel_handoff() is False
    assert agent._session_data.handoff is not None and agent._state_store.saved == 0


async def test_a_legacy_wait_that_muted_the_assistant_cannot_be_left(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.voice_agent.agent_tools.handoff as module

    async def publish(_session: Any) -> None: ...

    monkeypatch.setattr(module, "publish_booking_state", publish)
    queue = _Queue()
    agent, _ = _waiting_agent(queue)
    agent._handoff_wait_started = True

    assert await agent._cancel_handoff() is False
    assert queue.cancelled == []


class _GateAgent:
    """Just enough of AloSMAgent for the turn gate: it reads the same attributes in the same order."""

    def __init__(self, *, core: bool, wait_started: bool = False) -> None:
        self.heard: list[str] = []
        self._core = core
        self._handoff_wait_started = wait_started

    def _core_drives(self) -> bool:
        return self._core

    async def run_core_turn(self, text: str, confidence: float | None) -> bool:
        self.heard.append(text)
        return False


async def _through_the_gate(agent: _GateAgent, status: str, text: str) -> None:
    """Run the real gate from ``AloSMAgent.on_user_turn_completed`` against a stub."""
    from livekit.agents import StopResponse, llm

    from src.voice_agent.agent import AloSMAgent
    from src.voice_agent.session_data import HandoffState

    agent._session_data = _userdata()  # type: ignore[attr-defined]
    agent._session_data.handoff = HandoffState(handoff_id="h-1", status=status, reason_code="USER_REQUEST")  # type: ignore[attr-defined]
    with pytest.raises(StopResponse):
        await AloSMAgent.on_user_turn_completed(
            agent,  # type: ignore[arg-type]
            llm.ChatContext.empty(),
            llm.ChatMessage(role="user", content=[text]),
        )


async def test_while_waiting_the_engine_hears_the_turn_so_the_customer_can_come_back() -> None:
    agent = _GateAgent(core=True)

    await _through_the_gate(agent, "pending", "thôi không cần tổng đài nữa")

    assert agent.heard == ["thôi không cần tổng đài nữa"]


@pytest.mark.parametrize("status", ["accepted", "connected"])
async def test_once_an_operator_has_the_call_the_engine_hears_nothing(status: str) -> None:
    agent = _GateAgent(core=True)

    await _through_the_gate(agent, status, "thôi không cần tổng đài nữa")

    assert agent.heard == []


async def test_without_the_engine_driving_or_with_the_assistant_muted_nothing_is_heard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.voice_agent.agent as module

    async def no_rewrite(**_: Any) -> None: ...

    monkeypatch.setattr(module, "rewrite_livekit_user_turn", no_rewrite)
    legacy, muted = _GateAgent(core=False), _GateAgent(core=True, wait_started=True)
    legacy._transcript_rewriter = None  # type: ignore[attr-defined]

    await _through_the_gate(legacy, "pending", "thôi không cần tổng đài nữa")
    await _through_the_gate(muted, "pending", "thôi không cần tổng đài nữa")

    assert legacy.heard == [] and muted.heard == []
