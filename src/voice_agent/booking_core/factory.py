"""Build a :class:`CoreRuntime` for one call from worker-level settings."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from src.backend.maps.providers.factory import get_geocoding_provider, get_routing_provider
from src.backend.services.booking_service import BookingService
from src.backend.services.engine_gateway import DurableEngineGateway
from src.backend.services.engine_tools import EngineTools
from src.backend.services.maps_service import MapsService
from src.backend.services.quote_service import QuoteService
from src.core.engine.conversation.recording import RecordingSink
from src.voice_agent.booking_core.runtime import CoreRuntime
from src.voice_agent.booking_core.sink import LiveKitSink
from src.voice_agent.persistence import VoiceStateStore
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.state_sync import publish_booking_state

CoreFactory = Callable[[Any], CoreRuntime | None]


def make_core_factory(*, mode: str, state_store: VoiceStateStore) -> CoreFactory | None:
    """``None`` under ``legacy``; otherwise a factory the agent calls once its session exists."""

    if mode not in {"shadow", "core"}:
        return None

    def build(agent: Any) -> CoreRuntime | None:
        userdata: AloSMSessionData | None = agent._session_data
        if userdata is None:
            return None
        geocoder, router = get_geocoding_provider(), get_routing_provider()
        runtime_ref: list[CoreRuntime] = []

        if mode == "shadow":
            tools = EngineTools(geocoder=geocoder, router=router)
            sink: RecordingSink = RecordingSink()
        else:
            create_handoff: Callable[[str], Awaitable[str]] = agent._create_handoff
            gateway = DurableEngineGateway(
                session_id=userdata.app_session_id,
                user_id=userdata.user_id,
                maps=MapsService(),
                quotes=QuoteService(),
                bookings=BookingService(),
                create_handoff=create_handoff,
            )
            tools = EngineTools(
                geocoder=geocoder,
                router=router,
                create_booking=gateway.create_booking,
                request_handoff=gateway.request_handoff,
                on_quote=gateway.on_quote,
            )
            sink = LiveKitSink(
                session=agent.session,
                userdata=userdata,
                state_store=state_store,
                export_state=lambda: runtime_ref[0].export_state(),
                publish_legacy=lambda: publish_booking_state(agent.session),
            )
            userdata.set_core_republisher(sink.republish)
        runtime = CoreRuntime(
            mode="core" if mode == "core" else "shadow",
            call_id=userdata.call_id,
            user_id=userdata.user_id,
            display_name="Khách",
            phone_masked=None,
            tools=tools,
            sink=sink,
            restored=userdata.core_state if mode == "core" else None,
            cancel_handoff=agent._cancel_handoff if mode == "core" else None,
        )
        runtime_ref.append(runtime)
        return runtime

    return build


__all__ = ["CoreFactory", "make_core_factory"]
