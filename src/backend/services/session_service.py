from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from src.backend.config import get_settings
from src.backend.repositories.persistence_repository import PersistenceRepository
from src.backend.services.conversation_logger import ConversationLogger

if TYPE_CHECKING:
    from src.backend.services.engine_text_service import EngineTextService


class SessionService:
    sessions: dict[str, dict[str, object]] = {}
    _engine: EngineTextService | None = None
    _conversation_logger = ConversationLogger()

    def _engine_text(self) -> EngineTextService:
        engine = self._engine
        if engine is None:
            from src.backend.services.engine_text_service import EngineTextService

            engine = EngineTextService()
            type(self)._engine = engine
        return engine

    def __init__(self, repository: PersistenceRepository | None = None) -> None:
        self._repository = repository or PersistenceRepository()
        self._durable = get_settings().app_env != "test"

    async def create_session_durable(
        self,
        user_id: str,
        channel: str,
        device_id: str | None = None,
        *,
        phone: str | None = None,
    ) -> dict[str, object]:
        if not self._durable:
            return self.create_session(user_id, channel, device_id, phone=phone)
        session = await self._repository.create_session(
            user_id=user_id, channel=channel, device_id=device_id, phone=phone
        )
        self._conversation_logger.start_session(
            session_id=str(session["session_id"]), user_id=user_id, channel=channel, device_id=device_id
        )
        return {key: session[key] for key in ("session_id", "status", "channel", "created_at")}

    async def get_session_durable(self, session_id: str) -> dict[str, object]:
        if not self._durable:
            return self.get_session(session_id)
        session = await self._repository.get_session(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        return session

    async def update_session_durable(self, session_id: str, payload: dict[str, object]) -> dict[str, object]:
        if not self._durable:
            return self.update_session(session_id, payload)
        session = await self._repository.update_session(session_id, payload)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        return session

    async def resume_session_durable(self, session_id: str) -> dict[str, str]:
        updated = await self.update_session_durable(session_id, {"status": "ACTIVE"})
        return {"session_id": str(updated["session_id"]), "status": "resumed"}

    async def end_session_durable(self, session_id: str, reason: str) -> dict[str, str]:
        if not self._durable:
            return self.end_session(session_id, reason)
        ended_at = datetime.now(UTC)
        updated = await self._repository.update_session(
            session_id, {"status": "ENDED", "end_reason": reason, "ended_at": ended_at}
        )
        if updated is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        return {"session_id": session_id, "status": "ENDED", "ended_at": ended_at.isoformat()}

    async def reset_conversation_durable(self, session_id: str) -> dict[str, str]:
        if not self._durable:
            return self.reset_conversation(session_id)
        current = await self.get_session_durable(session_id)
        if current.get("status") != "ACTIVE":
            raise ValueError("Chỉ có thể đặt lại một phiên hội thoại đang hoạt động")
        fields = {
            "intent": None,
            "pickup": None,
            "destination": None,
            "vehicle_type": None,
            "confirmation_status": "pending",
            "failed_count": 0,
            "booking_id": None,
            "handoff_triggered": False,
            "handoff_id": None,
            "booking_lifecycle_status": None,
            "feedback": None,
            "current_workflow": None,
            "current_step": None,
            "agent_state": None,
            "voice_agent_state": None,
            "voice_state_revision": 0,
            "turn_sequence": 0,
        }
        await self.update_session_durable(session_id, fields)
        return {"session_id": session_id, "status": "ACTIVE", "reset_at": datetime.now(UTC).isoformat()}

    async def submit_feedback_durable(
        self, session_id: str, rating: int, comment: str | None = None
    ) -> dict[str, object]:
        if not self._durable:
            return self.submit_feedback(session_id, rating, comment)
        current = await self.get_session_durable(session_id)
        if current.get("booking_lifecycle_status") != "SUCCESS":
            raise ValueError("Chỉ có thể đánh giá sau khi đặt xe thành công")
        feedback = {"rating": rating, "comment": comment, "submitted_at": datetime.now(UTC).isoformat()}
        await self.update_session_durable(session_id, {"feedback": feedback})
        return {"session_id": session_id, "feedback": feedback}

    def create_session(
        self,
        user_id: str,
        channel: str,
        device_id: str | None = None,
        *,
        phone: str | None = None,
    ) -> dict[str, object]:
        session_id = f"sess_{uuid4().hex[:12]}"
        now = datetime.now(UTC).isoformat()
        log_path = self._conversation_logger.start_session(
            session_id=session_id,
            user_id=user_id,
            channel=channel,
            device_id=device_id,
        )
        self.sessions[session_id] = {
            "session_id": session_id,
            "call_id": f"call_{uuid4().hex[:8]}",
            "user_id": user_id,
            # SĐT có sẵn từ tài khoản (đăng ký bắt buộc phone) — Core Agent
            # (feature/agentic-ai) yêu cầu phone thật để tài xế liên hệ khi tạo
            # booking, nhưng KHÔNG hỏi lại trong hội thoại (giữ đúng lời hứa "không hỏi
            # số điện thoại, email hay thông tin riêng tư"): seed thẳng vào state của
            # Agent lúc khởi tạo phiên, xem _load_agent_state bên dưới. Agent chỉ hỏi
            # lại nếu tài khoản thật sự chưa có SĐT (phone=None).
            "user_phone": phone,
            "status": "ACTIVE",
            "channel": channel,
            "device_id": device_id,
            "created_at": now,
            "log_file": log_path.name,
            "intent": None,
            "pickup": None,
            "destination": None,
            "vehicle_type": None,
            "confirmation_status": "pending",
            "failed_count": 0,
            "booking_id": None,
            "handoff_triggered": False,
            "handoff_id": None,
            "booking_lifecycle_status": None,
            "feedback": None,
            "current_workflow": None,
            "current_step": None,
            "agent_state": None,
            "turn_sequence": 0,
        }
        return {"session_id": session_id, "status": "ACTIVE", "channel": channel, "created_at": now}

    def get_session(self, session_id: str) -> dict[str, object]:
        session = self.sessions.get(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        return session.copy()

    def update_session(self, session_id: str, payload: dict[str, object]) -> dict[str, object]:
        session = self.sessions.get(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        session.update(payload)
        return session.copy()

    def resume_session(self, session_id: str) -> dict[str, str]:
        session = self.sessions.get(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        session["status"] = "ACTIVE"
        return {"session_id": session_id, "status": "resumed"}

    def end_session(self, session_id: str, reason: str) -> dict[str, str]:
        session = self.sessions.get(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        log_file = session.get("log_file")
        if isinstance(log_file, str):
            self._conversation_logger.end_session(log_file, reason=reason)
        session.update({"status": "ENDED", "end_reason": reason})
        return {"session_id": session_id, "status": "ENDED", "ended_at": datetime.now(UTC).isoformat()}

    def reset_conversation(self, session_id: str) -> dict[str, str]:
        """Clear agent memory and transcript without ending or replacing a session."""
        session = self.sessions.get(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        if session.get("status") != "ACTIVE":
            raise ValueError("Chỉ có thể đặt lại một phiên hội thoại đang hoạt động")

        log_file = session.get("log_file")
        if isinstance(log_file, str):
            self._conversation_logger.reset_conversation(log_file)
        session.update(
            {
                "intent": None,
                "pickup": None,
                "destination": None,
                "vehicle_type": None,
                "confirmation_status": "pending",
                "failed_count": 0,
                "booking_id": None,
                "handoff_triggered": False,
                "handoff_id": None,
                "booking_lifecycle_status": None,
                "feedback": None,
                "current_workflow": None,
                "current_step": None,
                "agent_state": None,
                "voice_agent_state": None,
                "voice_state_revision": 0,
                "turn_sequence": 0,
            }
        )
        return {"session_id": session_id, "status": "ACTIVE", "reset_at": datetime.now(UTC).isoformat()}

    async def process_message(
        self,
        session_id: str,
        message: str,
        confidence: float | None = None,
        *,
        source: str = "TEXT",
    ) -> dict[str, object]:
        if self._durable:
            session = await self._repository.get_session(session_id)
        else:
            session = self.sessions.get(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        original_version = int(session.get("version") or 1)
        if session["status"] != "ACTIVE":
            raise ValueError("Phiên hội thoại đã kết thúc")

        # Voice input reaches this service only after LiveKit has produced the
        # final transcript. Text input uses the same normalization boundary.
        normalized_message = message.strip()

        response = await self._engine_text().handle(session, session_id, normalized_message, confidence)
        # Return the actual text sent to the engine. Voice transports have already
        # applied their canonical post-ASR rewrite before reaching this service.
        response["transcript"] = normalized_message
        response["transcript_rewrite"] = {
            "provider": "voice_layer" if source == "VOICE" else "none",
            "called": False,
            "applied": False,
            "status": "handled_upstream" if source == "VOICE" else "not_applicable",
        }
        self._log_conversation_turn(
            session,
            user_message=message.strip(),
            source=source,
            stt_confidence=confidence,
            response=response,
        )
        if self._durable:
            persisted = await self._repository.update_session(session_id, session, expected_version=original_version)
            if persisted is None:
                raise ValueError("SESSION_CONCURRENT_UPDATE")
            await self._repository.append_messages(
                session_id=session_id,
                turn_id=str(response.get("message_id", "turn")),
                user_text=message.strip(),
                agent_text=str(response.get("message", "")),
                source=source,
                confidence=confidence,
                action=str(response.get("action", "")),
            )
        return response

    async def start_conversation_durable(self, session_id: str) -> dict[str, object]:
        """Start the conversation engine and persist its initial snapshot."""
        session = await self._repository.get_session(session_id) if self._durable else self.sessions.get(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        if session.get("status") != "ACTIVE":
            raise ValueError("Phiên hội thoại đã kết thúc")
        original_version = int(session.get("version") or 1)
        response = await self._engine_text().start(session, session_id)
        if self._durable:
            persisted = await self._repository.update_session(session_id, session, expected_version=original_version)
            if persisted is None:
                raise ValueError("SESSION_CONCURRENT_UPDATE")
        return response

    async def process_command_durable(self, session_id: str, command: dict[str, object]) -> dict[str, object]:
        """Apply a validated UI command and store its redacted transcript delta."""
        session = await self._repository.get_session(session_id) if self._durable else self.sessions.get(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        if session.get("status") != "ACTIVE":
            raise ValueError("Phiên hội thoại đã kết thúc")
        original_version = int(session.get("version") or 1)
        response, applied = await self._engine_text().command(session, session_id, command)
        response["applied"] = applied
        response["command"] = command.get("type")
        transcript = response.get("transcript_entries")
        user_text = (
            " ".join(
                str(entry.get("text", ""))
                for entry in transcript
                if isinstance(entry, dict) and entry.get("role") == "customer"
            )
            if isinstance(transcript, list)
            else ""
        )
        self._log_conversation_turn(
            session,
            user_message=user_text,
            source="TEXT",
            stt_confidence=None,
            response=response,
        )
        if self._durable:
            persisted = await self._repository.update_session(session_id, session, expected_version=original_version)
            if persisted is None:
                raise ValueError("SESSION_CONCURRENT_UPDATE")
            if user_text or response.get("message"):
                await self._repository.append_messages(
                    session_id=session_id,
                    turn_id=str(response.get("message_id", "command")),
                    user_text=user_text,
                    agent_text=str(response.get("message", "")),
                    source="TEXT",
                    confidence=None,
                    action=str(response.get("action", "")),
                )
        return response

    @classmethod
    def _log_conversation_turn(
        cls,
        session: dict[str, object],
        *,
        user_message: str,
        source: str,
        stt_confidence: float | None,
        response: dict[str, object],
    ) -> None:
        log_file = session.get("log_file")
        if not isinstance(log_file, str) or not user_message:
            return
        cls._conversation_logger.log_turn(
            log_file,
            user_message=user_message,
            source=source,
            stt_confidence=stt_confidence,
            agent_message=str(response.get("message", "")),
            message_id=str(response.get("message_id", "")),
            action=str(response.get("action", "")),
            state=response.get("state") if isinstance(response.get("state"), dict) else None,
            booking=response.get("booking") if isinstance(response.get("booking"), dict) else None,
        )

    def submit_feedback(
        self,
        session_id: str,
        rating: int,
        comment: str | None = None,
    ) -> dict[str, object]:
        session = self.sessions.get(session_id)
        if session is None:
            raise KeyError("Không tìm thấy phiên hội thoại")
        if session.get("booking_lifecycle_status") != "SUCCESS":
            raise ValueError("Chỉ có thể đánh giá sau khi đặt xe thành công")
        feedback = {
            "rating": rating,
            "comment": comment,
            "submitted_at": datetime.now(UTC).isoformat(),
        }
        session["feedback"] = feedback
        return {"session_id": session_id, "feedback": feedback}
