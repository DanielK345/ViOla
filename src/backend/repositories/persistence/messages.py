"""Conversation messages."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select

from src.backend.db.models import (
    ConversationMessage,
)
from src.backend.repositories.persistence.common import _iso, _RepositoryBase
from src.core.engine.domain.pii import redact_text


class MessageRepositoryMixin(_RepositoryBase):
    async def append_handoff_message(
        self,
        *,
        session_id: str,
        handoff_id: str,
        role: str,
        text: str,
    ) -> dict[str, object]:
        now = datetime.now(UTC)
        row = ConversationMessage(
            session_id=session_id,
            turn_id=f"chat_{uuid4().hex[:32]}",
            sequence=1,
            role=role,
            source="HANDOFF_CHAT",
            text_redacted=redact_text(text.strip())[:2000],
            message_metadata={"handoff_id": handoff_id},
            created_at=now,
        )
        async with self.factory() as db, db.begin():
            db.add(row)
            await db.flush()
        return {
            "message_id": f"chat-{row.id}",
            "handoff_id": handoff_id,
            "role": role,
            "text": row.text_redacted,
            "created_at": _iso(row.created_at),
        }

    async def handoff_messages(self, *, session_id: str, handoff_id: str) -> list[dict[str, object]]:
        async with self.factory() as db:
            rows = (
                (
                    await db.execute(
                        select(ConversationMessage)
                        .where(
                            ConversationMessage.session_id == session_id,
                            ConversationMessage.source == "HANDOFF_CHAT",
                        )
                        .order_by(ConversationMessage.id)
                    )
                )
                .scalars()
                .all()
            )
            return [
                {
                    "message_id": f"chat-{row.id}",
                    "handoff_id": handoff_id,
                    "role": row.role,
                    "text": row.text_redacted,
                    "created_at": _iso(row.created_at),
                }
                for row in rows
                if isinstance(row.message_metadata, dict) and row.message_metadata.get("handoff_id") == handoff_id
            ]

    async def append_messages(
        self,
        *,
        session_id: str,
        turn_id: str,
        user_text: str,
        agent_text: str,
        source: str,
        confidence: float | None,
        action: str | None,
    ) -> None:
        async with self.factory() as db, db.begin():
            db.add_all(
                (
                    ConversationMessage(
                        session_id=session_id,
                        turn_id=turn_id,
                        sequence=1,
                        role="user",
                        source=source,
                        text_redacted=user_text,
                        stt_confidence=confidence,
                    ),
                    ConversationMessage(
                        session_id=session_id,
                        turn_id=turn_id,
                        sequence=2,
                        role="agent",
                        source="AGENT",
                        text_redacted=agent_text,
                        action=action,
                    ),
                )
            )

    async def conversation_messages(self, session_id: str) -> list[dict[str, object]]:
        async with self.factory() as db:
            rows = (
                (
                    await db.execute(
                        select(ConversationMessage)
                        .where(ConversationMessage.session_id == session_id)
                        .order_by(ConversationMessage.id)
                    )
                )
                .scalars()
                .all()
            )
            return [
                {
                    "timestamp": _iso(row.created_at),
                    "role": row.role,
                    "text": row.text_redacted,
                    "source": row.source,
                    "stt_confidence": row.stt_confidence,
                    "action": row.action,
                }
                for row in rows
            ]
