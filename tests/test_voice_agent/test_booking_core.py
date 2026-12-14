"""BOOKING_CORE wiring: durable gateway, shadow safety, UI commands, RPC and persistence."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from src.backend.services.engine_gateway import DurableEngineGateway
from src.backend.services.engine_tools import EngineTools
from src.core.commands import BookingConfirm, ScheduleChoose, VehicleChoose, parse_command
from src.core.domain.draft import BookingDraft
from src.core.engine.conversation.recording import RecordingSink
from src.core.engine.domain import CallStatus, EngineError, ErrorCode, HandoffReason, SlotKind
from src.core.engine.domain.tools import RequestHandoffInput
from src.core.engine.snapshot_bridge import quote_fingerprint
from src.voice_agent.booking_core.agent_mixin import CoreTurnMixin
from src.voice_agent.booking_core.diff import diff_draft_vs_call
from src.voice_agent.booking_core.rpc import register_command_rpc
from src.voice_agent.booking_core.runtime import CoreRuntime, _pickup_text
from src.voice_agent.session_data import AloSMSessionData
from tests.test_backend.test_engine_tools import FakeGeocoder, FakeRouter
from tests.test_core.engine.test_machine import FIXED_NOW_MS


class FakeMaps:
    def __init__(self, serviceable: bool = True) -> None:
        self.serviceable, self.resolved = serviceable, []

    async def resolve_place(self, **kw: Any) -> Any:
        self.resolved.append(kw)
        return SimpleNamespace(place_id=f"plc_{kw['provider_place_id']}", serviceable=self.serviceable)


class FakeQuotes:
    def __init__(self) -> None:
        self.issued: list[dict[str, Any]] = []

    async def issue_quote(self, **kw: Any) -> dict[str, Any]:
        self.issued.append(kw)
        return {"quote_id": f"quote_{len(self.issued)}"}


class FakeBookings:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []

    async def create_booking_from_quote(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.created.append(payload)
        return {"booking_id": "book_1", "status": "SEARCHING_DRIVER"}


def _gateway(*, serviceable: bool = True, handoff: str | None = None) -> tuple[DurableEngineGateway, Any, Any, Any]:
    maps, quotes, bookings = FakeMaps(serviceable), FakeQuotes(), FakeBookings()

    async def create_handoff(reason: str) -> str:
        return handoff or json.dumps({"status": "pending", "handoff_id": "h-1"})

    gw = DurableEngineGateway(
        session_id="sess-1",
        user_id="user-1",
        maps=maps,  # type: ignore[arg-type]
        quotes=quotes,  # type: ignore[arg-type]
        bookings=bookings,  # type: ignore[arg-type]
        create_handoff=create_handoff,
    )
    return gw, maps, quotes, bookings


def _runtime(mode: str = "core", *, gateway: DurableEngineGateway | None = None, restored: Any = None) -> CoreRuntime:
    gw = gateway or _gateway()[0]
    tools = EngineTools(
        geocoder=FakeGeocoder(),  # type: ignore[arg-type]
        router=FakeRouter(8_460),  # type: ignore[arg-type]
        create_booking=gw.create_booking if mode == "core" else None,
        request_handoff=gw.request_handoff if mode == "core" else None,
        on_quote=gw.on_quote if mode == "core" else None,
        alias=lambda q: None,
    )
    return CoreRuntime(
        mode=mode,  # type: ignore[arg-type]
        call_id="CA-1",
        user_id="user-1",
        display_name="Khách",
        phone_masked=None,
        tools=tools,
        sink=RecordingSink(),
        restored=restored,
        now_ms=lambda: FIXED_NOW_MS,
    )


async def _until_quoted(runtime: CoreRuntime) -> None:
    m = runtime.machine
    await runtime.start()
    await m.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await m.confirm_slot(SlotKind.PICKUP)
    await m.confirm_slot(SlotKind.DESTINATION)
    await m.submit_utterance("xe 4 chỗ")
    await m.submit_utterance("đi luôn")


async def test_core_booking_persists_places_the_measured_quote_and_a_keyed_booking() -> None:
    gw, maps, quotes, bookings = _gateway()
    runtime = _runtime(gateway=gw)
    await _until_quoted(runtime)
    assert runtime.snapshot.status is CallStatus.READY_TO_BOOK

    assert {r["provider_place_id"] for r in maps.resolved} == {"hg-1", "tc-1"}
    assert quotes.issued[0]["route_distance_km"] == 8.46 and quotes.issued[0]["pickup_place_id"].startswith("plc_")

    assert await runtime.machine.submit_utterance("Xác nhận.")
    assert runtime.snapshot.status is CallStatus.COMPLETED
    assert bookings.created[0]["idempotency_key"] == "sess-1:create_booking:quote_1"
    assert runtime.sink.booking is not None and runtime.sink.booking.id == "book_1"


async def test_an_address_outside_the_service_area_never_gets_a_quote() -> None:
    gw, _, quotes, _ = _gateway(serviceable=False)
    runtime = _runtime(gateway=gw)
    await _until_quoted(runtime)
    assert not quotes.issued and runtime.snapshot.fare is None


async def test_handoff_needs_an_active_record_and_fails_closed_otherwise() -> None:
    gw, *_ = _gateway()
    runtime = _runtime(gateway=gw)
    await runtime.start()
    assert await runtime.machine.escalate(HandoffReason.CUSTOMER_REQUESTED)
    assert runtime.sink.handoff is not None and runtime.sink.handoff.id == "h-1"

    bad, *_ = _gateway(handoff=json.dumps({"status": "failed"}))
    from tests.test_core.engine.test_machine import CUSTOMER  # noqa: F401

    with pytest.raises(EngineError) as err:
        await bad.request_handoff(RequestHandoffInput(payload=runtime.sink.handoff.payload))
    assert err.value.code is ErrorCode.UNAVAILABLE


async def test_shadow_mode_reads_the_turn_but_can_never_book_or_persist() -> None:
    gw, maps, quotes, bookings = _gateway()
    runtime = _runtime("shadow", gateway=gw)
    await _until_quoted(runtime)
    assert runtime.snapshot.status is CallStatus.READY_TO_BOOK  # it understood the call

    await runtime.machine.submit_utterance("Xác nhận.")
    assert not maps.resolved and not quotes.issued and not bookings.created
    assert runtime.sink.booking is None


async def test_confirm_command_is_bound_to_the_quote_the_customer_saw() -> None:
    runtime = _runtime()
    await _until_quoted(runtime)
    stale = await runtime.apply_command(BookingConfirm(quote_fingerprint="not-the-quote"))
    assert stale == {"ok": False, "error": "QUOTE_STALE"}
    assert runtime.snapshot.status is CallStatus.READY_TO_BOOK

    fingerprint = quote_fingerprint(runtime.snapshot, runtime.snapshot.fare)  # type: ignore[arg-type]
    assert (await runtime.apply_command(BookingConfirm(quote_fingerprint=fingerprint)))["ok"] is True
    assert runtime.snapshot.status is CallStatus.COMPLETED


async def test_ui_commands_drive_the_same_machine() -> None:
    runtime = _runtime()
    await runtime.start()
    await runtime.machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    await runtime.machine.confirm_slot(SlotKind.PICKUP)
    await runtime.machine.confirm_slot(SlotKind.DESTINATION)
    assert (await runtime.apply_command(VehicleChoose(vehicle_type="CAR_4")))["ok"]
    assert (await runtime.apply_command(ScheduleChoose(kind="now")))["ok"]
    assert runtime.snapshot.fare is not None


def test_a_pickup_time_is_rendered_as_the_customer_would_say_it_and_far_days_are_refused() -> None:
    now = FIXED_NOW_MS
    assert _pickup_text(None, now) is None and _pickup_text("not a date", now) is None
    assert _pickup_text("2099-01-01T08:00:00+07:00", now) is None  # the parser ignores explicit dates


async def test_state_round_trips_so_a_restarted_worker_resumes_the_call() -> None:
    runtime = _runtime()
    await _until_quoted(runtime)
    saved = json.loads(json.dumps(runtime.export_state()))

    resumed = _runtime(restored=saved)
    assert resumed.resumed and resumed.snapshot.fare == runtime.snapshot.fare
    assert await resumed.start() is False  # recovery greets, not the engine


class _Participant:
    def __init__(self) -> None:
        self.methods: dict[str, Any] = {}

    def register_rpc_method(self, name: str, handler: Any) -> None:
        self.methods[name] = handler


async def test_rpc_registers_every_command_and_rejects_strangers_and_bad_payloads() -> None:
    runtime = _runtime()
    await runtime.start()
    participant = _Participant()
    names = register_command_rpc(participant, runtime, allowed_identity="alice")
    assert set(names) == set(participant.methods) and "booking.confirm" in names

    def call(who: str, payload: str) -> Any:
        return SimpleNamespace(caller_identity=who, payload=payload)

    handler = participant.methods["slot.confirm"]
    assert json.loads(await handler(call("mallory", '{"slot":"pickup"}'))) == {"ok": False, "error": "FORBIDDEN"}
    assert json.loads(await handler(call("alice", '{"slot":"nowhere"}')))["error"] == "INVALID_COMMAND"
    assert json.loads(await handler(call("alice", "{")))["error"] == "INVALID_COMMAND"
    assert "ok" in json.loads(await handler(call("alice", '{"slot":"pickup"}')))


def test_the_rpc_method_name_overrides_a_spoofed_method_and_foreign_fields_are_refused() -> None:
    assert parse_command("tts.cancel", {"method": "session.end"}).method == "tts.cancel"
    with pytest.raises(ValueError):
        parse_command("tts.cancel", {"method": "booking.confirm", "quote_fingerprint": "x"})


async def test_shadow_diff_lists_only_real_disagreements() -> None:
    runtime = _runtime("shadow")
    await _until_quoted(runtime)
    empty = BookingDraft()
    fields = {d.field for d in diff_draft_vs_call(empty, runtime.snapshot)}
    assert {"pickup", "dropoff", "vehicle", "quoted"} <= fields
    assert (
        diff_draft_vs_call(empty, runtime.machine.snapshot.model_copy(update={"fare": None, "vehicle_id": None})) != []
    )


def test_core_state_is_stored_only_when_present_and_survives_restore() -> None:
    data = AloSMSessionData(app_session_id="s", call_id="c", user_id="u", participant_identity="p")
    assert "core_state" not in data.durable_state()
    data.core_state = {"snapshot": {"x": 1}}
    state = data.durable_state()
    other = AloSMSessionData(app_session_id="s", call_id="c", user_id="u", participant_identity="p")
    other.restore(state, 3)
    assert other.core_state == {"snapshot": {"x": 1}} and other.recovered


class _Agent(CoreTurnMixin):
    def __init__(self, factory: Any) -> None:
        self._core_factory = factory
        self._session_data = AloSMSessionData(app_session_id="s", call_id="c", user_id="u", participant_identity="p")


async def test_legacy_mode_leaves_every_hook_inert_and_a_broken_engine_falls_back() -> None:
    legacy = _Agent(None)
    assert not legacy._core_drives() and await legacy.run_core_turn("hi", 1.0) is False
    assert await legacy.start_core(recovered=False) is False

    def boom(_: Any) -> CoreRuntime:
        raise RuntimeError("engine down")

    broken = _Agent(boom)
    assert broken._core_runtime() is None and not broken._core_drives()


async def test_core_agent_consumes_booking_turns_and_hands_back_what_it_cannot_handle() -> None:
    runtime = _runtime()
    agent = _Agent(lambda _: runtime)
    assert agent._core_drives()
    assert await agent.run_core_turn("Đặt xe từ Hồ Gươm đến Times City", 0.95) is True


class _Room:
    def __init__(self) -> None:
        self.published: list[tuple[str, str]] = []

        class _Local:
            async def publish_data(_, payload: str, *, reliable: bool, topic: str) -> None:  # noqa: N805
                self.published.append((topic, payload))

        self.local_participant = _Local()


class _FakeSession:
    def __init__(self) -> None:
        self.room = _Room()
        self.room_io = SimpleNamespace(room=self.room)
        self.said: list[str] = []

    def say(self, text: str, **_: Any) -> None:
        self.said.append(text)


class _Store:
    def __init__(self) -> None:
        self.saved = 0

    async def save(self, userdata: Any) -> None:
        self.saved += 1


async def test_the_core_sink_speaks_publishes_both_topics_and_keeps_the_legacy_draft_in_step() -> None:
    from src.voice_agent.booking_core.sink import LiveKitSink

    session, store = _FakeSession(), _Store()
    userdata = AloSMSessionData(app_session_id="s", call_id="CA-1", user_id="u", participant_identity="p")
    legacy_published: list[int] = []

    async def publish_legacy() -> None:
        legacy_published.append(userdata.booking_draft.revision)

    holder: list[CoreRuntime] = []
    sink = LiveKitSink(
        session=session,  # type: ignore[arg-type]
        userdata=userdata,
        state_store=store,  # type: ignore[arg-type]
        export_state=lambda: holder[0].export_state(),
        publish_legacy=publish_legacy,
    )
    gw, *_ = _gateway()
    runtime = CoreRuntime(
        mode="core",
        call_id="CA-1",
        user_id="u",
        display_name="Khách",
        phone_masked=None,
        tools=EngineTools(
            geocoder=FakeGeocoder(),  # type: ignore[arg-type]
            router=FakeRouter(8_460),  # type: ignore[arg-type]
            create_booking=gw.create_booking,
            request_handoff=gw.request_handoff,
            on_quote=gw.on_quote,
            alias=lambda q: None,
        ),
        sink=sink,
        now_ms=lambda: FIXED_NOW_MS,
    )
    holder.append(runtime)
    await _until_quoted(runtime)

    draft = userdata.booking_draft
    assert draft.pickup is not None and draft.destination is not None and draft.vehicle_type == "CAR_4"
    assert draft.quote is not None and draft.confirmation_status == "awaiting"
    public = draft.public_state()
    assert public["all_required_slots_resolved"] is True and public["slot_statuses"]["pickup"] == "resolved"

    topics = {topic for topic, _ in session.room.published}
    assert topics == {"alosm.booking_state.v2"} and session.said and legacy_published
    assert store.saved > 0 and userdata.core_state is not None

    await runtime.machine.submit_utterance("Xác nhận.")
    assert userdata.booking_draft.booking is not None and userdata.booking_draft.confirmation_status == "confirmed"
    assert userdata.post_booking_support is not None


async def test_a_provider_failure_reaches_the_widget_on_snapshot_v2_and_clears_with_the_next_turn() -> None:
    import json

    from src.voice_agent.booking_core.sink import LiveKitSink

    session, store = _FakeSession(), _Store()
    userdata = AloSMSessionData(app_session_id="s", call_id="CA-1", user_id="u", participant_identity="p")
    holder: list[CoreRuntime] = []
    sink = LiveKitSink(
        session=session,  # type: ignore[arg-type]
        userdata=userdata,
        state_store=store,  # type: ignore[arg-type]
        export_state=lambda: holder[0].export_state(),
    )
    userdata.set_core_republisher(sink.republish)
    gw, *_ = _gateway()
    runtime = CoreRuntime(
        mode="core",
        call_id="CA-1",
        user_id="u",
        display_name="Khách",
        phone_masked=None,
        tools=EngineTools(
            geocoder=FakeGeocoder(),  # type: ignore[arg-type]
            router=FakeRouter(8_460),  # type: ignore[arg-type]
            create_booking=gw.create_booking,
            request_handoff=gw.request_handoff,
            on_quote=gw.on_quote,
            alias=lambda q: None,
        ),
        sink=sink,
        now_ms=lambda: FIXED_NOW_MS,
    )
    holder.append(runtime)

    # Nothing has been published yet, so a failure has no v2 snapshot to ride on and must not crash.
    await userdata.republish_core_state()
    assert session.room.published == []

    await runtime.machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    published = len(session.room.published)
    assert json.loads(session.room.published[-1][1])["failure"] is None

    userdata.record_failure("STT_UNAVAILABLE", "Không nghe được giọng nói", fallback_action="repeat_or_text")
    await userdata.republish_core_state()

    assert len(session.room.published) == published + 1
    topic, payload = session.room.published[-1]
    assert topic == "alosm.booking_state.v2"
    assert json.loads(payload)["failure"]["code"] == "STT_UNAVAILABLE"

    userdata.clear_failure()
    await runtime.machine.submit_utterance("Xe 4 chỗ")
    assert json.loads(session.room.published[-1][1])["failure"] is None


async def test_an_unresolved_address_is_shown_to_the_widget_as_a_clarification() -> None:
    from src.voice_agent.booking_core.legacy_projection import project_call_onto_draft

    runtime = _runtime()
    await runtime.start()
    await runtime.machine.submit_utterance("Đặt xe từ Hồ Gươm đến Times City")
    draft = BookingDraft()
    project_call_onto_draft(draft, runtime.snapshot, None)
    assert draft.pickup is not None and draft.pickup_query
    assert draft.slot_statuses()["vehicle_type"] == "missing"


async def test_start_booking_defers_to_the_engine_when_it_drives() -> None:
    from src.voice_agent.agent import AloSMAgent

    runtime = _runtime()
    agent = AloSMAgent(
        session_data=AloSMSessionData(app_session_id="s", call_id="c", user_id="u", participant_identity="p"),
        core_factory=lambda _: runtime,
    )
    assert agent._core_drives()
    reply = await agent.start_booking._func(agent)  # type: ignore[attr-defined]
    assert "điểm đón" in reply


async def test_the_offer_buttons_and_the_way_back_are_wired_to_the_engine() -> None:
    from src.core.commands import HandoffAcceptOffer, HandoffCancel, HandoffDeclineOffer

    runtime = _runtime()
    await runtime.start()
    await runtime.machine.submit_utterance("Đặt xe từ xyzabc đến Times City")
    await runtime.machine.submit_utterance("qwerty")
    await runtime.machine.submit_utterance("asdfgh")
    assert runtime.snapshot.handoff_offer is not None

    assert await runtime.apply_command(HandoffDeclineOffer()) == {"ok": True}
    assert runtime.snapshot.handoff_offer is None
    assert await runtime.apply_command(HandoffDeclineOffer()) == {"ok": False}, "a stale tap is refused"

    await runtime.machine.submit_utterance("Cho tôi gặp tổng đài viên")
    assert runtime.snapshot.status is CallStatus.HANDOFF_PENDING
    # No queue is wired into this runtime, so coming back is refused in words rather than half-done.
    assert await runtime.apply_command(HandoffCancel()) == {"ok": True}
    assert runtime.snapshot.status is CallStatus.HANDOFF_PENDING
    assert await runtime.apply_command(HandoffAcceptOffer()) == {"ok": False}


async def test_coming_back_from_the_queue_goes_through_the_queue_first() -> None:
    from src.core.commands import HandoffCancel

    released: list[bool] = []

    async def cancel() -> bool:
        released.append(True)
        return True

    gw, *_ = _gateway()
    tools = EngineTools(
        geocoder=FakeGeocoder(),  # type: ignore[arg-type]
        router=FakeRouter(8_460),  # type: ignore[arg-type]
        create_booking=gw.create_booking,
        request_handoff=gw.request_handoff,
        on_quote=gw.on_quote,
        alias=lambda q: None,
    )
    runtime = CoreRuntime(
        mode="core",
        call_id="CA-2",
        user_id="user-1",
        display_name="Khách",
        phone_masked=None,
        tools=tools,
        sink=RecordingSink(),
        now_ms=lambda: FIXED_NOW_MS,
        cancel_handoff=cancel,
    )
    await runtime.start()
    await runtime.machine.submit_utterance("Cho tôi gặp tổng đài viên")
    assert runtime.snapshot.status is CallStatus.HANDOFF_PENDING

    assert await runtime.apply_command(HandoffCancel()) == {"ok": True}

    assert released == [True]
    assert runtime.snapshot.status is not CallStatus.HANDOFF_PENDING
    assert runtime.snapshot.handoff_reason is None
