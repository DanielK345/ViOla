from datetime import UTC, datetime
from uuid import uuid4

from src.backend.config import get_settings
from src.backend.hitl.errors import HandoffNotFoundError
from src.backend.hitl.hub import HitlHub, get_hub
from src.backend.repositories.handoff_repository import HandoffRepository, get_handoff_repository
from src.backend.repositories.persistence_repository import PersistenceRepository
from src.backend.schemas.handoff import HandoffStatus
from src.backend.services.handoff_privacy import sanitize_handoff_payload, sanitize_handoff_record
from src.core.engine.domain.pii import redact_text

_memory_chat: dict[str, list[dict[str, object]]] = {}


class HandoffService:
    def __init__(
        self,
        repository: HandoffRepository | None = None,
        *,
        persistence: PersistenceRepository | None = None,
        hub: HitlHub | None = None,
    ) -> None:
        self._repository = repository or get_handoff_repository()
        self._injected_persistence = persistence is not None
        self._persistence = persistence or PersistenceRepository()
        self._hub = hub or get_hub()

    def _use_memory(self) -> bool:
        """The in-memory store serves the test environment, unless a real repository was injected."""
        return get_settings().app_env == "test" and not self._injected_persistence

    def _publish(self, record: dict[str, object]) -> dict[str, object]:
        safe = sanitize_handoff_record(record)
        self._hub.publish_queue(safe)
        return safe

    async def create_handoff_durable(self, payload: dict[str, object]) -> dict[str, object]:
        payload = sanitize_handoff_payload(payload)
        if self._use_memory():
            return self.create_handoff(payload)
        values = {
            "session_id": str(payload.get("session_id", "")),
            "reason": str(payload.get("reason", "unknown")),
            "reason_code": str(payload.get("reason_code", "UNABLE_TO_CONTINUE")),
            "summary": str(payload.get("summary", "")),
            "pending_action": payload.get("pending_action"),
            "priority": int(payload.get("priority", 50)),
            "severity": str(payload.get("severity", "NORMAL")),
            "queue": str(payload.get("queue", "GENERAL_OPERATOR")),
            "requires_immediate_transfer": bool(payload.get("requires_immediate_transfer", False)),
            "status": HandoffStatus.PENDING.value,
            "room_name": payload.get("room_name"),
            "context_snapshot": payload.get("context_snapshot"),
        }
        return self._publish(await self._persistence.create_handoff(values))

    async def list_handoffs_durable(self, status: str) -> list[dict[str, object]]:
        if self._use_memory():
            return self.list_handoffs(status)
        records = await self._persistence.list_handoffs(HandoffStatus(status).value)
        return [sanitize_handoff_record(record) for record in records]

    async def get_handoff_durable(self, handoff_id: str) -> dict[str, object] | None:
        if self._use_memory():
            record = self._repository.get(handoff_id)
        else:
            record = await self._persistence.get_handoff(handoff_id)
        return sanitize_handoff_record(record) if record is not None else None

    async def accept_handoff_durable(self, handoff_id: str, operator_id: str | None = None) -> dict[str, object]:
        if self._use_memory():
            return self.accept_handoff(handoff_id, operator_id)
        record = await self._persistence.accept_handoff(handoff_id, operator_id)
        self._publish(record)
        return {
            "handoff_id": handoff_id,
            "status": HandoffStatus.ACCEPTED.value,
            "accepted_at": record["accepted_at"],
            "operator_id": operator_id,
        }

    async def release_handoff_durable(self, handoff_id: str, operator_id: str) -> dict[str, object]:
        """Return an accepted call to the queue. Durable only: the in-memory store has no seats."""
        return self._publish(await self._persistence.release_handoff(handoff_id, operator_id))

    async def mark_customer_left_durable(
        self, *, session_id: str | None = None, handoff_id: str | None = None
    ) -> list[dict[str, object]]:
        records = await self._persistence.mark_customer_left(session_id=session_id, handoff_id=handoff_id)
        return [self._publish(record) for record in records]

    async def cancel_waiting_handoff_durable(self, *, session_id: str, note: str) -> bool:
        """Close this session's still-pending handoff at the customer's request.

        False when there is nothing left to close, which is how the caller learns an operator got there first.
        """
        records = await self._persistence.cancel_waiting_handoff(session_id=session_id, note=note)
        for record in records:
            self._publish(record)
        return bool(records)

    async def repair_seats_durable(self) -> list[dict[str, object]]:
        """Run at boot: puts back any call a seat holds beyond its first."""
        return [self._publish(record) for record in await self._persistence.repair_seats()]

    async def list_queue_durable(self, *, closed_limit: int = 20) -> list[dict[str, object]]:
        records = await self._persistence.list_queue(closed_limit=closed_limit)
        return [sanitize_handoff_record(record) for record in records]

    async def require_handoff(self, handoff_id: str) -> dict[str, object]:
        record = await self.get_handoff_durable(handoff_id)
        if record is None:
            raise HandoffNotFoundError()
        return record

    async def connect_handoff_durable(self, handoff_id: str, operator_id: str) -> dict[str, object]:
        if self._use_memory():
            record = self._repository.get(handoff_id)
            if record is None or record.get("status") != "accepted" or record.get("operator_id") != operator_id:
                raise KeyError("Handoff không ở trạng thái accepted")
            updated = self._repository.update(
                handoff_id, {"status": HandoffStatus.CONNECTED.value, "connected_at": datetime.now(UTC)}
            )
            return sanitize_handoff_record(updated or record)
        record = await self._persistence.connect_handoff(handoff_id, operator_id)
        if record is None:
            raise KeyError("Handoff không ở trạng thái accepted")
        return self._publish(record)

    async def resolve_handoff_durable(
        self,
        handoff_id: str,
        operator_id: str,
        *,
        reason: str | None = None,
        note: str | None = None,
        outcome: dict[str, object] | None = None,
    ) -> dict[str, object]:
        if self._use_memory():
            record = self._repository.get(handoff_id)
            if record is None or record.get("operator_id") != operator_id:
                raise KeyError("Không có quyền kết thúc handoff")
            updated = self._repository.update(
                handoff_id,
                {
                    "status": HandoffStatus.RESOLVED.value,
                    "resolved_at": datetime.now(UTC),
                    "resolution_reason": reason,
                    "resolution_note": (note or "").strip() or None,
                    **({"outcome_json": outcome} if outcome is not None else {}),
                },
            )
            return sanitize_handoff_record(updated or record)
        record = await self._persistence.resolve_handoff(
            handoff_id, operator_id, reason=reason, note=note, outcome=outcome
        )
        if record is None:
            raise KeyError("Không có quyền kết thúc handoff")
        return self._publish(record)

    async def list_handoff_messages_durable(
        self, *, session_id: str, handoff_id: str
    ) -> list[dict[str, object]]:
        if self._use_memory():
            return list(_memory_chat.get(handoff_id, []))
        return await self._persistence.handoff_messages(session_id=session_id, handoff_id=handoff_id)

    async def send_handoff_message_durable(
        self, *, session_id: str, handoff_id: str, role: str, text: str
    ) -> dict[str, object]:
        clean = redact_text(text.strip())[:2000]
        if not clean:
            raise ValueError("HANDOFF_MESSAGE_REQUIRED")
        if self._use_memory():
            message = {
                "message_id": f"chat_{uuid4().hex[:16]}",
                "handoff_id": handoff_id,
                "role": role,
                "text": clean,
                "created_at": datetime.now(UTC),
            }
            _memory_chat.setdefault(handoff_id, []).append(message)
            return message
        return await self._persistence.append_handoff_message(
            session_id=session_id,
            handoff_id=handoff_id,
            role=role,
            text=clean,
        )

    def create_handoff(self, payload: dict[str, object]) -> dict[str, object]:
        payload = sanitize_handoff_payload(payload)
        record = {
            "handoff_id": f"handoff_{uuid4().hex[:8]}",
            "session_id": payload.get("session_id", ""),
            "reason": payload.get("reason", "unknown"),
            "reason_code": payload.get("reason_code", "UNABLE_TO_CONTINUE"),
            "summary": payload.get("summary", ""),
            "pending_action": payload.get("pending_action"),
            "priority": payload.get("priority", 50),
            "severity": payload.get("severity", "NORMAL"),
            "queue": payload.get("queue", "GENERAL_OPERATOR"),
            "requires_immediate_transfer": payload.get("requires_immediate_transfer", False),
            "status": HandoffStatus.PENDING.value,
            "created_at": datetime.now(UTC),
            "accepted_at": None,
            "connected_at": None,
            "resolved_at": None,
            "operator_id": None,
            "room_name": payload.get("room_name"),
            "context_snapshot": payload.get("context_snapshot"),
        }
        return sanitize_handoff_record(self._repository.create(record))

    def list_handoffs(self, status: str) -> list[dict[str, object]]:
        normalized = HandoffStatus(status).value
        return [sanitize_handoff_record(record) for record in self._repository.list_by_status(normalized)]

    def accept_handoff(self, handoff_id: str, operator_id: str | None = None) -> dict[str, object]:
        accepted_at = datetime.now(UTC)
        record = self._repository.get(handoff_id)
        if record is None or record.get("status") != HandoffStatus.PENDING.value:
            raise KeyError("Handoff không ở trạng thái pending")
        updated = self._repository.update(
            handoff_id,
            {
                "status": HandoffStatus.ACCEPTED.value,
                "accepted_at": accepted_at,
                "operator_id": operator_id,
            },
        )
        if updated is None:
            raise KeyError("Không tìm thấy yêu cầu chuyển tổng đài viên")
        return {
            "handoff_id": handoff_id,
            "status": HandoffStatus.ACCEPTED.value,
            "accepted_at": accepted_at,
            "operator_id": operator_id,
        }
