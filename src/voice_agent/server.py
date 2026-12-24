"""LiveKit AgentServer worker for the ViOla voice runtime."""

from __future__ import annotations

import asyncio
import logging
import time

from livekit.agents import (
    AgentServer,
    JobContext,
    JobProcess,
    cli,
    inference,
    vad,
)
from livekit.agents.voice.room_io import AudioInputOptions, RoomOptions, TextInputOptions

from src.backend.services.knowledge_service import KnowledgeService
from src.backend.services.pricing_service import PricingService
from src.backend.services.speech_settings_service import SpeechSettingsService
from src.voice_agent.agent import AloSMAgent
from src.voice_agent.booking_core.factory import make_core_factory
from src.voice_agent.config import get_livekit_voice_settings
from src.voice_agent.lifecycle.audio_track_logging import register_room_audio_track_logging
from src.voice_agent.lifecycle.customer_presence import register_customer_presence
from src.voice_agent.lifecycle.greeting import request_initial_greeting
from src.voice_agent.lifecycle.operator_takeover import register_operator_takeover
from src.voice_agent.lifecycle.provider_failure import register_provider_failure_sync
from src.voice_agent.lifecycle.text_input import _handle_text_input
from src.voice_agent.model_factory import build_stt_chain, build_tts_chain
from src.voice_agent.observability import LiveKitSessionObserver, SessionEventLog
from src.voice_agent.persistence import DatabaseVoiceStateStore, VoiceStateStore
from src.voice_agent.restore import restore_session_data
from src.voice_agent.session_data import AloSMSessionData
from src.voice_agent.session_factory import build_agent_session, build_session_data
from src.voice_agent.speech.settings import SpeechAllowlist
from src.voice_agent.state_sync import publish_booking_state
from src.voice_agent.transcript_rewrite import build_transcript_rewriter
from src.voice_agent.worker_logging import _configure_worker_console_logging

logger = logging.getLogger(__name__)




_STATE_STORE_KEY = "alosm_voice_state_store"
_PROCESS_STORE_READY_KEY = "alosm_process_store_ready"
_PREWARMED_VAD_KEY = "alosm_prewarmed_vad"
_PREWARMED_KNOWLEDGE_KEY = "alosm_prewarmed_knowledge"
_PREWARMED_PRICING_KEY = "alosm_prewarmed_pricing"












_server_settings = get_livekit_voice_settings()
server = AgentServer(
    ws_url=_server_settings.livekit_url or None,
    api_key=_server_settings.livekit_api_key.get_secret_value() or None,
    api_secret=_server_settings.livekit_api_secret.get_secret_value() or None,
    num_idle_processes=_server_settings.livekit_num_idle_processes,
)


def prepare_process(proc: JobProcess) -> None:
    """Prewarm process-local model and state resources before job assignment."""

    # AgentServer 1.6.6 invokes setup_fnc synchronously before creating the job
    # event loop. Do not open asyncpg connections here: pooled asyncio connections
    # cannot be transferred to the different loop used by the RTC job.
    from src.backend.observability.langfuse_client import LangfuseTracingConfig, configure_langfuse_tracing

    configure_langfuse_tracing(
        LangfuseTracingConfig(
            enabled=_server_settings.langfuse_enabled,
            public_key=_server_settings.langfuse_public_key.get_secret_value(),
            secret_key=_server_settings.langfuse_secret_key.get_secret_value(),
            host=_server_settings.langfuse_host,
            environment=_server_settings.langfuse_environment,
            service_name="alosm-livekit-worker",
        )
    )

    proc.userdata[_STATE_STORE_KEY] = DatabaseVoiceStateStore()
    proc.userdata[_PREWARMED_VAD_KEY] = inference.VAD(model="silero")
    # Policy and pricing catalogs are local, validated and static for the
    # process lifetime. Load them during LiveKit prewarm so a FAQ turn never
    # adds file I/O or catalog validation latency to the first user request.
    proc.userdata[_PREWARMED_KNOWLEDGE_KEY] = KnowledgeService()
    proc.userdata[_PREWARMED_PRICING_KEY] = PricingService()
    proc.userdata[_PROCESS_STORE_READY_KEY] = True


server.setup_fnc = prepare_process


def _process_state_store(ctx: JobContext) -> DatabaseVoiceStateStore:
    state_store = ctx.proc.userdata.get(_STATE_STORE_KEY)
    return state_store if isinstance(state_store, DatabaseVoiceStateStore) else DatabaseVoiceStateStore()


def _process_vad(ctx: JobContext) -> vad.VAD | None:
    model = ctx.proc.userdata.get(_PREWARMED_VAD_KEY)
    return model if isinstance(model, vad.VAD) else None


async def _connect_room_early(ctx: JobContext) -> float:
    """Join the assigned Room before any state restore or model/session setup."""

    started_at = time.monotonic()
    await ctx.connect()
    return round((time.monotonic() - started_at) * 1000, 3)


def _process_knowledge(ctx: JobContext) -> KnowledgeService | None:
    service = ctx.proc.userdata.get(_PREWARMED_KNOWLEDGE_KEY)
    return service if isinstance(service, KnowledgeService) else None


def _process_pricing(ctx: JobContext) -> PricingService | None:
    service = ctx.proc.userdata.get(_PREWARMED_PRICING_KEY)
    return service if isinstance(service, PricingService) else None


async def _timed_restore(
    userdata: AloSMSessionData,
    state_store: VoiceStateStore,
    timeout_seconds: float,
) -> tuple[bool, float]:
    started = time.monotonic()
    recovered = await restore_session_data(
        userdata,
        state_store,
        timeout_seconds=timeout_seconds,
    )
    return recovered, round((time.monotonic() - started) * 1000, 3)






@server.rtc_session(agent_name=get_livekit_voice_settings().livekit_agent_name)
async def alosm_voice_session(ctx: JobContext) -> None:
    """Run one LiveKit AgentSession for one Room call."""

    job_entry_at = time.time()
    room_connect_duration_ms = await _connect_room_early(ctx)

    settings = get_livekit_voice_settings()
    transcript_rewriter = None
    if settings.booking_core == "core":
        # The engine reads each turn itself; an LLM rewrite of the transcript is off the main path.
        logger.info("Voice transcript rewrite skipped: BOOKING_CORE=core")
    else:
        transcript_rewriter = build_transcript_rewriter(settings)
        if transcript_rewriter is None:
            rewrite_uses_openrouter = bool(
                settings.voice_transcript_rewrite_base_url
                and "openrouter.ai" in settings.voice_transcript_rewrite_base_url.casefold()
            )
            rewrite_key_configured = bool(
                (
                    settings.openrouter_api_key.get_secret_value()
                    if rewrite_uses_openrouter
                    else settings.openai_api_key.get_secret_value()
                ).strip()
            )
            logger.warning(
                "Voice transcript rewrite unavailable enabled=%s key_configured=%s",
                settings.voice_transcript_rewrite_enabled,
                rewrite_key_configured,
            )
        else:
            logger.info(
                "Voice transcript rewrite ready model=%s reasoning=%s timeout_seconds=%.2f context_pairs=%d",
                transcript_rewriter.model,
                transcript_rewriter.reasoning_effort,
                transcript_rewriter.timeout_seconds,
                transcript_rewriter.context_window_turns,
            )
            ctx.add_shutdown_callback(transcript_rewriter.client.close)
    userdata = build_session_data(ctx, settings)
    from src.backend.observability.langfuse_client import (
        activate_langfuse_context,
        flush_langfuse,
        get_langfuse_provider,
    )

    activate_langfuse_context(
        session_id=userdata.app_session_id,
        user_id=userdata.user_id,
        call_id=userdata.call_id,
    )
    if get_langfuse_provider() is not None:

        async def flush_voice_traces() -> None:
            await asyncio.to_thread(flush_langfuse, settings.langfuse_flush_timeout_seconds)

        ctx.add_shutdown_callback(flush_voice_traces)
    event_log = SessionEventLog(
        enabled=settings.livekit_debug_event_log,
        include_transcripts=settings.livekit_debug_transcripts,
        directory=settings.livekit_debug_log_dir,
        userdata=userdata,
        room_name=ctx.room.name,
    )
    await event_log.start()
    ctx.add_shutdown_callback(event_log.close)
    event_log.emit(
        "worker_milestone",
        event_created_at=job_entry_at,
        milestone="job_entry",
    )
    event_log.emit(
        "worker_milestone",
        milestone="room_connected",
        duration_ms=room_connect_duration_ms,
    )

    state_store = _process_state_store(ctx)
    knowledge_service = _process_knowledge(ctx)
    pricing_service = _process_pricing(ctx)
    event_log.emit(
        "worker_milestone",
        milestone="process_setup_status",
        state_store_ready=bool(ctx.proc.userdata.get(_PROCESS_STORE_READY_KEY)),
        vad_prewarmed=_process_vad(ctx) is not None,
        knowledge_prewarmed=knowledge_service is not None,
        pricing_prewarmed=pricing_service is not None,
    )
    restore_task = asyncio.create_task(
        _timed_restore(
            userdata,
            state_store,
            settings.livekit_state_restore_timeout_seconds,
        ),
        name=f"restore-voice-state-{userdata.call_id}",
    )
    # Let asyncpg begin checkout/query I/O, then construct the LiveKit pipeline
    # while that network operation is in flight. The Agent itself is created only
    # after restore completes, preserving its recovered-context instructions.
    await asyncio.sleep(0)
    session_build_started = time.monotonic()
    try:
        vad_model = _process_vad(ctx) or inference.VAD(model="silero")
        allow = SpeechAllowlist()
        effective = await SpeechSettingsService(allowlist=allow).get(use_cache=True)
        speech = effective.settings
        (stt_model, stt_ids), (tts_model, tts_ids) = await asyncio.gather(
            build_stt_chain(settings, allow, speech, vad=vad_model),
            build_tts_chain(settings, allow, speech),
        )
        logger.info(
            "speech.chain_selected stt=%s tts=%s version=%s source=%s",
            stt_ids, tts_ids, effective.version, effective.source,
        )
        session = build_agent_session(
            settings,
            userdata=userdata,
            vad_model=vad_model,
            stt_model=stt_model,
            tts_model=tts_model,
            attempt_timeout_seconds=speech.attempt_timeout_seconds,
        )
    except BaseException:
        restore_task.cancel()
        await asyncio.gather(restore_task, return_exceptions=True)
        raise
    event_log.emit(
        "worker_milestone",
        milestone="agent_session_built",
        duration_ms=round((time.monotonic() - session_build_started) * 1000, 3),
    )
    recovered, restore_duration_ms = await restore_task
    event_log.emit(
        "worker_milestone",
        milestone="state_restore_completed",
        duration_ms=restore_duration_ms,
        recovered=recovered,
        persistence_enabled=userdata.persistence_enabled,
    )
    drain_provider_failures = register_provider_failure_sync(session, state_store)
    ctx.add_shutdown_callback(drain_provider_failures)
    chirp_voice = (
        settings.livekit_tts_voice if settings.livekit_tts_model == "chirp_3"
        else settings.livekit_google_tts_fallback_voice
    )
    voices = {
        "blaze-tts": (settings.blaze_tts_model, settings.blaze_speaker_id),
        "google-gemini-tts": (settings.livekit_tts_model, settings.livekit_tts_voice),
        "google-chirp3hd": ("chirp_3", chirp_voice),
        "vieneu": (allow.local_tts_model, speech.local_tts_voice),
    }
    selected_voices = dict(voices[provider_id] for provider_id in tts_ids)
    LiveKitSessionObserver(event_log, tts_voices=selected_voices).register(session)
    primary_model, primary_voice = voices[tts_ids[0]] if tts_ids else (None, None)
    register_room_audio_track_logging(ctx, event_log)
    event_log.emit(
        "session_configured",
        stt_provider=stt_ids[0] if stt_ids else None,
        stt_model=stt_model.model if stt_model else None,
        stt_language=settings.stt_language_code,
        llm_provider=settings.livekit_llm_provider,
        llm_model=settings.llm_model_name,
        tts_provider=tts_ids[0] if tts_ids else None,
        tts_model=primary_model,
        tts_voice=primary_voice,
        tts_language=settings.livekit_tts_language,
        turn_detection=settings.livekit_turn_detection,
        endpointing_mode=settings.livekit_endpointing_mode,
        endpointing_min_delay=settings.livekit_endpointing_min_delay_seconds,
        endpointing_max_delay=settings.livekit_endpointing_max_delay_seconds,
        interruption_mode=settings.livekit_interruption_mode,
        interruption_min_duration=settings.livekit_interruption_min_duration_seconds,
        interruption_min_words=settings.livekit_interruption_min_words,
        transcription_timeout=settings.livekit_transcription_timeout_seconds,
        policy_catalog_version=(
            knowledge_service.retriever.catalog.catalog_version if knowledge_service is not None else None
        ),
        pricing_catalog_version=pricing_service.catalog.version if pricing_service is not None else None,
    )
    session_start_started = time.monotonic()
    event_log.emit("worker_milestone", milestone="session_start_called")
    agent = AloSMAgent(
        state_store=state_store,
        session_data=userdata,
        knowledge_service=knowledge_service,
        pricing_service=pricing_service,
        transcript_rewriter=transcript_rewriter,
        core_factory=make_core_factory(mode=settings.booking_core, state_store=state_store),
    )
    await session.start(
        room=ctx.room,
        agent=agent,
        record=settings.livekit_record_audio,
        room_options=RoomOptions(
            text_input=TextInputOptions(text_input_cb=_handle_text_input),
            audio_input=AudioInputOptions(
                # Native LiveKit input processing. Enhanced cancellation remains
                # opt-in because its plugin is separately metered and not installed.
                auto_gain_control=True,
                pre_connect_audio=True,
            ) if stt_model is not None else False,
            audio_output=tts_model is not None,
            close_on_disconnect=True,
            delete_room_on_close=settings.livekit_delete_room_on_close,
        ),
    )
    event_log.emit(
        "worker_milestone",
        milestone="session_started",
        duration_ms=round((time.monotonic() - session_start_started) * 1000, 3),
    )
    drain_operator_takeover = register_operator_takeover(session, state_store)
    ctx.add_shutdown_callback(drain_operator_takeover)
    ctx.add_shutdown_callback(register_customer_presence(session))
    await publish_booking_state(session)
    event_log.emit("worker_milestone", milestone="initial_state_published")
    if not await agent.start_core(recovered=recovered):
        request_initial_greeting(session, recovered=recovered)
    event_log.emit("worker_milestone", milestone="greeting_requested")


if __name__ == "__main__":
    _configure_worker_console_logging()
    cli.run_app(server)
