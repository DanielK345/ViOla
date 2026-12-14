"""Application boundary for a native LiveKit handoff function tool."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from src.backend.services.handoff_service import HandoffService
from src.voice_agent.safety import SafetyClassifier, normalize_user_text
from src.voice_agent.session_data import AloSMSessionData


class DurableHandoffService(Protocol):
    async def create_handoff_durable(self, payload: dict[str, object]) -> dict[str, object]: ...

    async def cancel_waiting_handoff_durable(self, *, session_id: str, note: str) -> bool: ...


class HandoffToolsService:
    def __init__(
        self,
        service: DurableHandoffService | None = None,
        safety_classifier: SafetyClassifier | None = None,
    ) -> None:
        self._service = service or HandoffService()
        self._safety_classifier = safety_classifier or SafetyClassifier()

    async def cancel_waiting(self, session_id: str) -> bool:
        """Withdraw this session's handoff if no operator has taken it yet."""
        return await self._service.cancel_waiting_handoff_durable(
            session_id=session_id, note="CUSTOMER_RESUMED_ASSISTANT"
        )

    def _classify(self, reason: str) -> tuple[str, int, str, str, bool]:
        safety = self._safety_classifier.assess(reason)
        if safety.is_emergency:
            return (
                safety.reason_code,
                safety.priority,
                safety.severity,
                safety.queue,
                safety.requires_immediate_transfer,
            )
        text = normalize_user_text(reason)
        if any(token in text for token in ("tai xe khong cho", "tai xe khong den", "khong nhan chuyen", "bo khach")):
            return "ACTIVE_TRIP_NO_SHOW", 90, "HIGH", "ACTIVE_TRIP_SUPPORT", True
        if any(token in text for token in ("tru tien sai", "thanh toan", "hoan tien", "khieu nai")):
            return "PAYMENT_DISPUTE", 80, "HIGH", "PAYMENT_OPERATOR", False
        if any(token in text for token in ("khong nghe ro", "nhan dien", "stt", "noi lai nhieu lan")):
            return "LOW_CONFIDENCE", 70, "HIGH", "GENERAL_OPERATOR", False
        if any(token in text for token in ("loi he thong", "khong tao duoc", "bao gia loi")):
            return "PROVIDER_FAILURE", 70, "HIGH", "GENERAL_OPERATOR", False
        return "USER_REQUEST", 60, "NORMAL", "GENERAL_OPERATOR", False

    async def create(
        self,
        userdata: AloSMSessionData,
        *,
        reason: str,
        room_name: str | None = None,
        extra_context: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        draft = userdata.booking_draft
        summary_parts = [f"Lý do: {reason}"]
        if draft.pickup:
            summary_parts.append(f"Điểm đón: {draft.pickup.display_name}")
        if draft.destination:
            summary_parts.append(f"Điểm đến: {draft.destination.display_name}")
        if draft.vehicle_type:
            summary_parts.append(f"Loại xe: {draft.vehicle_type}")
        if draft.quote:
            summary_parts.append(f"Báo giá: {draft.quote.fare_amount} {draft.quote.currency}")
        if userdata.last_failure:
            summary_parts.append(f"Lỗi gần nhất: {userdata.last_failure.code}")

        context_snapshot = {
            "schema_version": "1",
            "summary": draft.conversation_summary(),
            "booking_state": draft.public_state(),
            "last_failure": userdata.last_failure.model_dump(mode="json") if userdata.last_failure else None,
        }
        if extra_context:
            # The engine's latest snapshot and redacted transcript. Only these two keys are accepted; the
            # backend sanitizer validates and redacts them again before an operator sees anything.
            context_snapshot.update({key: extra_context[key] for key in ("snapshot", "transcript") if key in extra_context})
        reason_code, priority, severity, queue, immediate = self._classify(reason)
        return await self._service.create_handoff_durable(
            {
                "session_id": userdata.app_session_id,
                "reason": reason[:100],
                "reason_code": reason_code,
                # Deliberately excludes raw transcript and account PII; the
                # revisioned booking snapshot keeps only the location context
                # the operator needs to continue the ride request.
                "summary": "; ".join(summary_parts),
                "pending_action": "CONTINUE_BOOKING",
                "priority": priority,
                "severity": severity,
                "queue": queue,
                "requires_immediate_transfer": immediate,
                "room_name": room_name,
                "context_snapshot": context_snapshot,
            }
        )
