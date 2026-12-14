"""Barge-in in core mode: what happens to speech the agent had queued.

LiveKit interrupts the sentence that is *playing* when a customer talks over it,
and nothing else. The engine can queue several sentences in one turn, so without
help the ones behind the interrupted sentence played after the customer had
already moved on — the agent finished a question that had just been answered.
These tests pin the part of that which this repo owns: dropping the stale queue
at the start of the next customer turn, and making ``tts.cancel`` mean silence.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from src.core.commands import TtsCancel
from src.voice_agent.booking_core.runtime import CoreRuntime
from src.voice_agent.booking_core.sink import LiveKitSink
from src.voice_agent.session_data import AloSMSessionData
from tests.test_backend.test_engine_tools import FakeGeocoder, FakeRouter
from tests.test_core.engine.test_machine import FIXED_NOW_MS
from tests.test_voice_agent.test_booking_core import _gateway


class _Handle:
    """The slice of ``SpeechHandle`` the sink relies on."""

    def __init__(self, text: str, *, interruptible: bool = True) -> None:
        self.text = text
        self._interruptible = interruptible
        self.interrupted = False
        self._done = False
        self.forced = False

    def done(self) -> bool:
        return self._done or self.interrupted

    def interrupt(self, *, force: bool = False) -> _Handle:
        if not self._interruptible:
            raise RuntimeError("this speech does not allow interruptions")
        self.interrupted, self.forced = True, force
        return self

    def finish(self) -> None:
        self._done = True


class _Participant:
    async def publish_data(self, payload: str, *, reliable: bool, topic: str) -> None:  # noqa: ARG002
        return None


class _Session:
    def __init__(self) -> None:
        self.handles: list[_Handle] = []
        self.room_io = SimpleNamespace(room=SimpleNamespace(local_participant=_Participant()))
        self.interrupts: list[bool] = []
        self.fail_interrupt = False

    def say(self, text: str, **_: Any) -> _Handle:
        handle = _Handle(text)
        self.handles.append(handle)
        return handle

    async def interrupt(self, *, force: bool = False) -> None:
        if self.fail_interrupt:
            raise RuntimeError("session is closing")
        self.interrupts.append(force)


class _Store:
    async def save(self, userdata: Any) -> None:
        return None


def _call() -> tuple[CoreRuntime, LiveKitSink, _Session]:
    session = _Session()
    userdata = AloSMSessionData(app_session_id="s", call_id="CA-1", user_id="u", participant_identity="p")
    holder: list[CoreRuntime] = []
    sink = LiveKitSink(
        session=session,  # type: ignore[arg-type]
        userdata=userdata,
        state_store=_Store(),  # type: ignore[arg-type]
        export_state=lambda: holder[0].export_state(),
    )
    gw, *_ = _gateway()
    from src.backend.services.engine_tools import EngineTools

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
    return runtime, sink, session


class TestStaleSpeech:
    async def test_speech_queued_before_the_customer_spoke_is_dropped(self) -> None:
        _, sink, session = _call()
        await sink.speak("Điểm đón là Hồ Hoàn Kiếm. Thông tin này đã đúng chưa ạ?")
        await sink.speak("Anh chị muốn đi đến đâu ạ?")

        dropped = sink.cancel_stale_speech()

        assert dropped == 2
        assert all(handle.interrupted and handle.forced for handle in session.handles)

    async def test_speech_that_already_finished_is_left_alone(self) -> None:
        _, sink, session = _call()
        await sink.speak("Xin chào")
        session.handles[0].finish()

        assert sink.cancel_stale_speech() == 0
        assert not session.handles[0].interrupted

    async def test_an_uninterruptible_message_keeps_playing(self) -> None:
        """The emergency guidance is spoken with interruptions off on purpose."""
        _, sink, session = _call()
        await sink.speak("Câu thường")
        protected = _Handle("Hướng dẫn khẩn cấp", interruptible=False)
        sink._pending_speech.append(protected)  # noqa: SLF001

        assert sink.cancel_stale_speech() == 1
        assert not protected.interrupted
        assert session.handles[0].interrupted

    async def test_a_new_customer_turn_clears_the_queue_before_the_engine_answers(self) -> None:
        runtime, sink, session = _call()
        await runtime.handle_turn("Đặt xe từ Hồ Gươm đến Hồ Gươm")
        stale = list(session.handles)
        assert stale

        await runtime.handle_turn("khoan đã, đến Times City")

        assert all(handle.interrupted for handle in stale)
        reply = session.handles[len(stale) :]
        assert reply and not any(handle.interrupted for handle in reply)
        assert "Điểm đón là" in reply[-1].text

    async def test_typed_text_supersedes_queued_speech_too(self) -> None:
        from src.core.commands import TextInput

        runtime, _, session = _call()
        await runtime.handle_turn("Đặt xe từ Hồ Gươm đến Times City")
        stale = list(session.handles)

        await runtime.apply_command(TextInput(text="đến Nội Bài"))

        assert all(handle.interrupted for handle in stale)


class TestCancelFromTheScreen:
    async def test_tts_cancel_drops_the_queue_and_interrupts_what_is_playing(self) -> None:
        runtime, sink, session = _call()
        await sink.speak("Câu một")
        await sink.speak("Câu hai")

        result = await runtime.apply_command(TtsCancel())

        assert result == {"ok": True}
        assert all(handle.interrupted for handle in session.handles)
        assert session.interrupts == [True]

    async def test_tts_cancel_still_succeeds_when_nothing_is_playing(self) -> None:
        runtime, _, session = _call()
        session.fail_interrupt = True

        assert await runtime.apply_command(TtsCancel()) == {"ok": True}

    async def test_the_call_goes_on_after_a_cancel(self) -> None:
        runtime, _, session = _call()
        await runtime.handle_turn("Đặt xe từ Hồ Gươm đến Times City")
        await runtime.apply_command(TtsCancel())
        spoken = len(session.handles)

        await runtime.handle_turn("đúng rồi")

        assert len(session.handles) > spoken
