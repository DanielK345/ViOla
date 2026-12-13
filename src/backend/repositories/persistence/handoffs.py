"""Operator handoff requests."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select

from src.backend.db.models import (
    Handoff,
)
from src.backend.repositories.persistence.common import _RepositoryBase


class HandoffRepositoryMixin(_RepositoryBase):
    async def create_handoff(self, values: Mapping[str, object]) -> dict[str, object]:
        row = Handoff(id=f"handoff_{uuid4().hex[:8]}", **values)
        async with self.factory() as db, db.begin():
            db.add(row)
            await db.flush()
        return self._handoff_dict(row)

    async def list_handoffs(self, status: str) -> list[dict[str, object]]:
        async with self.factory() as db:
            rows = (
                (
                    await db.execute(
                        select(Handoff)
                        .where(Handoff.status == status)
                        .order_by(Handoff.priority.desc(), Handoff.created_at.desc(), Handoff.id.desc())
                    )
                )
                .scalars()
                .all()
            )
            return [self._handoff_dict(row) for row in rows]

    async def get_handoff(self, handoff_id: str) -> dict[str, object] | None:
        async with self.factory() as db:
            row = await db.get(Handoff, handoff_id)
            return self._handoff_dict(row) if row is not None else None

    async def connect_handoff(self, handoff_id: str, operator_id: str) -> dict[str, object] | None:
        async with self.factory() as db, db.begin():
            row = (
                await db.execute(select(Handoff).where(Handoff.id == handoff_id).with_for_update())
            ).scalar_one_or_none()
            if row is None or row.status != "accepted" or row.operator_id != operator_id:
                return None
            row.status, row.connected_at = "connected", datetime.now(UTC)
            return self._handoff_dict(row)

    async def resolve_handoff(
        self,
        handoff_id: str,
        operator_id: str,
        *,
        reason: str | None = None,
        note: str | None = None,
        outcome: dict[str, object] | None = None,
    ) -> dict[str, object] | None:
        async with self.factory() as db, db.begin():
            row = (
                await db.execute(select(Handoff).where(Handoff.id == handoff_id).with_for_update())
            ).scalar_one_or_none()
            if row is None or row.operator_id != operator_id or row.status not in {"accepted", "connected"}:
                return None
            row.status, row.resolved_at = "resolved", datetime.now(UTC)
            row.resolution_reason = reason
            row.resolution_note = (note or "").strip() or None
            if outcome is not None:
                row.outcome_json = outcome
            return self._handoff_dict(row)

    @staticmethod
    def _handoff_dict(row: Handoff) -> dict[str, object]:
        return {
            "handoff_id": row.id,
            "session_id": row.session_id,
            "reason": row.reason,
            "reason_code": row.reason_code,
            "summary": row.summary,
            "pending_action": row.pending_action,
            "priority": row.priority,
            "severity": row.severity,
            "queue": row.queue,
            "requires_immediate_transfer": row.requires_immediate_transfer,
            "status": row.status,
            "created_at": row.created_at,
            "accepted_at": row.accepted_at,
            "connected_at": row.connected_at,
            "resolved_at": row.resolved_at,
            "operator_id": row.operator_id,
            "room_name": row.room_name,
            "context_snapshot": row.context_snapshot,
            "outcome_json": row.outcome_json,
            "customer_left_at": row.customer_left_at,
            "resolution_reason": row.resolution_reason,
            "resolution_note": row.resolution_note,
        }
