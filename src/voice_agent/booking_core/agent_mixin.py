"""Agent-side hooks for ``BOOKING_CORE``: who handles a turn, greeting and RPC registration."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from src.voice_agent.booking_core.diff import diff_draft_vs_call
from src.voice_agent.booking_core.rpc import register_command_rpc
from src.voice_agent.booking_core.runtime import CoreRuntime

if TYPE_CHECKING:
    from src.voice_agent.booking_core.factory import CoreFactory

logger = logging.getLogger(__name__)


class CoreTurnMixin:
    """Mixed into ``AloSMAgent``. Everything is a no-op while ``BOOKING_CORE=legacy``."""

    _core_factory: CoreFactory | None = None
    _core: CoreRuntime | None = None
    _core_built: bool = False
    _shadow_tasks: set[asyncio.Task[Any]]

    def _core_runtime(self) -> CoreRuntime | None:
        if not self._core_built:
            self._core_built = True
            if self._core_factory is not None:
                try:
                    self._core = self._core_factory(self)
                except Exception:
                    # A broken engine must never take the call down; legacy keeps working.
                    logger.exception("booking core unavailable; falling back to legacy")
        return self._core

    def _core_drives(self) -> bool:
        core = self._core_runtime()
        return core is not None and core.mode == "core"

    def handoff_context(self) -> dict[str, object] | None:
        """Snapshot and redacted transcript for a handoff. Only when the engine is driving the call."""

        core = self._core_runtime()
        userdata = getattr(self, "_session_data", None)
        if core is None or core.mode != "core" or userdata is None:
            return None
        return core.handoff_context(session_id=userdata.app_session_id, recovered=userdata.recovered)

    async def start_core(self, *, recovered: bool) -> bool:
        """Register command RPC and greet a new call. True when the engine did the greeting."""

        core = self._core_runtime()
        if core is None or core.mode != "core":
            return False
        userdata = getattr(self, "_session_data", None)
        session = getattr(self, "session", None)
        try:
            participant = session.room_io.room.local_participant
            register_command_rpc(participant, core, allowed_identity=userdata.participant_identity)
        except Exception:
            logger.exception("could not register booking command RPC")
        if recovered or core.resumed:
            return False
        return await core.start()

    async def run_core_turn(self, text: str, confidence: float | None) -> bool:
        """Core mode: True when the engine answered and the LLM must stay silent."""

        core = self._core_runtime()
        if core is None or core.mode != "core":
            return False
        return await core.handle_turn(text, confidence)

    def observe_shadow_turn(self, text: str, confidence: float | None) -> None:
        """Shadow mode: let the engine read the turn off the critical path and log the disagreement."""

        core = self._core_runtime()
        if core is None or core.mode != "shadow":
            return
        self._log_shadow_diff(core)
        if not hasattr(self, "_shadow_tasks"):
            self._shadow_tasks = set()
        task = asyncio.create_task(core.handle_turn(text, confidence))
        self._shadow_tasks.add(task)
        task.add_done_callback(self._shadow_tasks.discard)

    def _log_shadow_diff(self, core: CoreRuntime) -> None:
        userdata = getattr(self, "_session_data", None)
        if userdata is None:
            return
        diffs = diff_draft_vs_call(userdata.booking_draft, core.snapshot)
        if diffs:
            logger.info(
                "booking_core.shadow_diff session=%s %s",
                userdata.app_session_id,
                [(d.field, d.legacy, d.core) for d in diffs],
            )
