"""Ride sessions and durable voice-agent state."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, update

from src.backend.db.models import (
    RideSession,
)
from src.backend.repositories.persistence.common import _iso, _RepositoryBase


def _session_dict(row: RideSession) -> dict[str, object]:
    voice_state = row.voice_agent_state if isinstance(row.voice_agent_state, dict) else {}
    booking_draft = voice_state.get("booking_draft")
    booking_draft = booking_draft if isinstance(booking_draft, dict) else {}
    lifecycle = str(voice_state.get("lifecycle_status") or "active")
    has_completed_booking = bool(booking_draft.get("booking"))
    voice_session_terminal = row.status != "ACTIVE" or lifecycle in {"completed", "cancelled"} or has_completed_booking
    resumable_fields = (
        "pickup_query",
        "pickup",
        "destination_query",
        "destination",
        "vehicle_type",
        "quote",
        "booking",
    )
    has_resumable_voice_state = (
        row.status == "ACTIVE"
        and lifecycle == "active"
        and not has_completed_booking
        and any(booking_draft.get(field) for field in resumable_fields)
    )
    return {
        "session_id": row.id,
        "call_id": row.call_id,
        "user_id": row.user_id,
        "user_phone": row.user_phone,
        "status": row.status,
        "channel": row.channel,
        "device_id": row.device_id,
        "intent": row.intent,
        "pickup": row.pickup,
        "destination": row.destination,
        "vehicle_type": row.vehicle_type,
        "confirmation_status": row.confirmation_status,
        "failed_count": row.failed_count,
        "booking_id": row.booking_id,
        "handoff_triggered": row.handoff_triggered,
        "handoff_id": row.handoff_id,
        "booking_lifecycle_status": row.booking_lifecycle_status,
        "feedback": row.feedback,
        "current_workflow": row.current_workflow,
        "current_step": row.current_step,
        "agent_state": row.agent_state,
        "voice_agent_state": row.voice_agent_state,
        "voice_state_revision": row.voice_state_revision,
        "has_resumable_voice_state": has_resumable_voice_state,
        "voice_session_terminal": voice_session_terminal,
        "turn_sequence": row.turn_sequence,
        "version": row.version,
        "created_at": _iso(row.created_at),
        "ended_at": _iso(row.ended_at),
        "end_reason": row.end_reason,
    }


class SessionRepositoryMixin(_RepositoryBase):
    async def create_session(
        self, *, user_id: str, channel: str, device_id: str | None, phone: str | None
    ) -> dict[str, object]:
        now = datetime.now(UTC)
        row = RideSession(
            id=f"sess_{uuid4().hex[:12]}",
            call_id=f"call_{uuid4().hex[:8]}",
            user_id=user_id,
            user_phone=phone,
            status="ACTIVE",
            channel=channel,
            device_id=device_id,
            confirmation_status="pending",
            failed_count=0,
            turn_sequence=0,
            version=1,
            created_at=now,
        )
        async with self.factory() as db, db.begin():
            db.add(row)
        return _session_dict(row)

    async def get_session(self, session_id: str) -> dict[str, object] | None:
        async with self.factory() as db:
            row = await db.get(RideSession, session_id)
            return _session_dict(row) if row else None

    async def get_voice_agent_state(self, session_id: str) -> dict[str, object] | None:
        """Load the isolated LiveKit business document without raw transcript/audio."""

        async with self.factory() as db:
            row = await db.get(RideSession, session_id)
            if row is None:
                return None
            return {
                "session_id": row.id,
                "user_id": row.user_id,
                "status": row.status,
                "state": row.voice_agent_state,
                "revision": row.voice_state_revision,
            }

    async def save_voice_agent_state(
        self,
        session_id: str,
        state: Mapping[str, object],
        *,
        expected_revision: int,
        terminal_updates: Mapping[str, object] | None = None,
    ) -> dict[str, object] | None:
        """Optimistically persist one LiveKit state revision in a short transaction."""

        async with self.factory() as db, db.begin():
            values: dict[str, object] = {
                "voice_agent_state": dict(state),
                "voice_state_revision": RideSession.voice_state_revision + 1,
                "updated_at": datetime.now(UTC),
            }
            if terminal_updates:
                allowed_terminal_fields = {
                    "status",
                    "booking_id",
                    "booking_lifecycle_status",
                    "confirmation_status",
                    "end_reason",
                    "ended_at",
                }
                values.update({key: value for key, value in terminal_updates.items() if key in allowed_terminal_fields})
                values["version"] = RideSession.version + 1
            statement = (
                update(RideSession)
                .where(
                    RideSession.id == session_id,
                    RideSession.voice_state_revision == expected_revision,
                )
                .values(**values)
                .returning(RideSession.voice_state_revision)
            )
            revision = (await db.execute(statement)).scalar_one_or_none()
            if revision is None:
                return None
            return {"session_id": session_id, "revision": int(revision)}

    async def update_session(
        self, session_id: str, updates: Mapping[str, object], *, expected_version: int | None = None
    ) -> dict[str, object] | None:
        allowed = {
            "status",
            "channel",
            "device_id",
            "intent",
            "pickup",
            "destination",
            "vehicle_type",
            "confirmation_status",
            "failed_count",
            "booking_id",
            "handoff_triggered",
            "current_workflow",
            "current_step",
            "end_reason",
            "ended_at",
            "user_phone",
            "agent_state",
            "turn_sequence",
            "handoff_id",
            "booking_lifecycle_status",
            "feedback",
            "voice_agent_state",
            "voice_state_revision",
        }
        values = {key: value for key, value in updates.items() if key in allowed}
        values["updated_at"] = datetime.now(UTC)
        async with self.factory() as db, db.begin():
            statement = update(RideSession).where(RideSession.id == session_id)
            if expected_version is not None:
                statement = statement.where(RideSession.version == expected_version)
            statement = statement.values(**values, version=RideSession.version + 1).returning(RideSession)
            row = (await db.execute(statement)).scalar_one_or_none()
            return _session_dict(row) if row else None

    async def list_sessions(self, user_id: str) -> list[dict[str, object]]:
        async with self.factory() as db:
            rows = (
                (
                    await db.execute(
                        select(RideSession)
                        .where(RideSession.user_id == user_id)
                        .order_by(RideSession.created_at.desc())
                    )
                )
                .scalars()
                .all()
            )
            return [_session_dict(row) for row in rows]
