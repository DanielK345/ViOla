"""Conversation messages."""

from __future__ import annotations

from sqlalchemy import select

from src.backend.db.models import (
    ConversationMessage,
)
from src.backend.repositories.persistence.common import _iso, _RepositoryBase


class MessageRepositoryMixin(_RepositoryBase):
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
