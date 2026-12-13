import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from uuid import uuid4

from src.backend.repositories.persistence_repository import PersistenceRepository
from src.backend.services.quote_service import QuoteService

logger = logging.getLogger(__name__)


class BookingService:
    def __init__(
        self, repository: PersistenceRepository | None = None, quote_service: QuoteService | None = None
    ) -> None:
        self._repository = repository or PersistenceRepository()
        self._quote_service = quote_service or QuoteService(repository=self._repository)

    async def create_booking_from_quote(self, payload: dict[str, object]) -> dict[str, object]:
        started = time.perf_counter()
        quote_id = str(payload.get("quote_id") or payload.get("fare_estimate_id") or "")
        user_id = str(payload.get("user_id") or "")
        session_id = str(payload.get("session_id") or "")
        idempotency_key = str(payload.get("idempotency_key") or "")
        if not all((quote_id, user_id, session_id, idempotency_key)):
            raise ValueError("BOOKING_QUOTE_CONTEXT_REQUIRED")

        expected = {
            "pickup_place_id": payload.get("pickup_place_id"),
            "destination_place_id": payload.get("destination_place_id"),
            "vehicle_type": payload.get("vehicle_type"),
        }
        request_payload = {"quote_id": quote_id, "user_id": user_id, "session_id": session_id, **expected}
        schedule = payload.get("schedule")
        if isinstance(schedule, dict):
            # A changed pickup time is a materially different booking request.
            # Keep the key absent for immediate/legacy bookings so retries made
            # before this field was added retain their original request hash.
            request_payload["schedule"] = schedule
        request_hash = hashlib.sha256(
            json.dumps(request_payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        create_started = time.perf_counter()
        try:
            result = await self._repository.create_booking_from_quote(
                quote_id=quote_id,
                user_id=user_id,
                session_id=session_id,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                pickup=payload.get("pickup") if isinstance(payload.get("pickup"), dict) else None,
                destination=payload.get("destination") if isinstance(payload.get("destination"), dict) else None,
                schedule=schedule if isinstance(schedule, dict) else None,
                eta_minutes=None,
                pickup_place_id=str(expected["pickup_place_id"]) if expected["pickup_place_id"] is not None else None,
                destination_place_id=(
                    str(expected["destination_place_id"]) if expected["destination_place_id"] is not None else None
                ),
                vehicle_type=str(expected["vehicle_type"]) if expected["vehicle_type"] is not None else None,
                quote_verifier=self._quote_service.verify_quote,
            )
        except Exception:
            logger.info(
                "[PERF-BOOKING] stage=booking.create_transaction session_id=%s duration_ms=%.3f result=error",
                session_id,
                (time.perf_counter() - create_started) * 1000,
            )
            raise
        logger.info(
            "[PERF-BOOKING] stage=booking.create_transaction session_id=%s duration_ms=%.3f result=ok",
            session_id,
            (time.perf_counter() - create_started) * 1000,
        )
        logger.info(
            "[PERF-BOOKING] stage=booking_service.create_booking_from_quote session_id=%s duration_ms=%.3f result=ok",
            session_id,
            (time.perf_counter() - started) * 1000,
        )
        return result

    async def get_booking_durable(self, booking_id: str) -> dict[str, object] | None:
        return await self._repository.booking(booking_id)

    async def list_bookings_for_user_durable(self, user_id: str) -> list[dict[str, object]]:
        return await self._repository.bookings_for_user(user_id)

    async def cancel_booking_durable(
        self, booking_id: str, idempotency_key: str, user_id: str | None = None
    ) -> dict[str, object] | None:
        return await self._repository.cancel_booking(booking_id, user_id, idempotency_key)

    bookings_by_key: dict[str, dict[str, object]] = {}
    # booking_id -> record (mọi booking, bất kể tạo qua đường nào) — phục vụ
    # GET /api/v1/bookings (lịch sử) và GET /api/v1/trips/status (tra cứu theo booking).
    bookings_by_id: dict[str, dict[str, object]] = {}
    _order: list[str] = []  # thứ tự tạo, để list theo mới nhất trước

    def create_booking(self, payload: dict[str, object]) -> dict[str, object]:
        key = str(payload.get("idempotency_key") or "")
        if key and key in self.bookings_by_key:
            return {**self.bookings_by_key[key], "status": "ALREADY_CREATED"}
        booking = {
            "booking_id": f"book_{uuid4().hex[:8]}",
            "status": "SEARCHING_DRIVER",
            "estimated_fare": int(payload.get("estimated_fare") or 85000),
            "currency": "VND",
            "eta_minutes": 5,
            "user_id": payload.get("user_id"),
            "pickup": payload.get("pickup"),
            "destination": payload.get("destination"),
            "vehicle_type": payload.get("vehicle_type"),
            "phone_number": payload.get("phone_number"),
            "created_at": datetime.now(UTC).isoformat(),
        }
        if key:
            self.bookings_by_key[key] = booking
        self.bookings_by_id[booking["booking_id"]] = booking
        self._order.append(booking["booking_id"])
        return booking

    def create_booking_from_session(self, session: dict[str, object]) -> dict[str, object]:
        return self.create_booking(
            {
                "idempotency_key": f"{session['session_id']}:create_booking:1",
                "estimated_fare": 85000,
                "user_id": session.get("user_id"),
                "pickup": session.get("pickup"),
                "destination": session.get("destination"),
                "vehicle_type": session.get("vehicle_type"),
            }
        )

    def legacy_create_booking(self, payload: dict[str, object]) -> dict[str, object]:
        return {
            "booking_id": f"book_{uuid4().hex[:8]}",
            "status": "pending",
            "eta_minutes": None,
        }

    def get_booking(self, booking_id: str) -> dict[str, object] | None:
        return self.bookings_by_id.get(booking_id)

    def cancel_booking(self, booking_id: str, idempotency_key: str) -> dict[str, object] | None:
        """Huỷ booking thật (đổi status, không xoá record) — dùng cho tool
        `cancel_booking` của Core Agent (feature/agentic-ai). Idempotent theo
        `idempotency_key` giống `create_booking`: gọi lại cùng key trả cùng kết quả,
        không huỷ 2 lần."""
        key = idempotency_key.strip()
        if key and key in self.bookings_by_key:
            cached = self.bookings_by_key[key]
            if cached.get("status") == "CANCELLED":
                return cached
        booking = self.bookings_by_id.get(booking_id)
        if booking is None:
            return None
        booking["status"] = "CANCELLED"
        booking["cancelled_at"] = datetime.now(UTC).isoformat()
        if key:
            self.bookings_by_key[key] = booking
        return booking

    def list_bookings_for_user(self, user_id: str) -> list[dict[str, object]]:
        """Mới nhất trước — dùng cho `GET /api/v1/bookings` (Activity/lịch sử chuyến)."""
        return [
            self.bookings_by_id[booking_id]
            for booking_id in reversed(self._order)
            if self.bookings_by_id[booking_id].get("user_id") == user_id
        ]

    def find_active_bookings_for_phone(self, phone_number: str, *, limit: int = 5) -> list[dict[str, object]]:
        """Tra cứu chuyến theo số điện thoại (tool `lookup_trip` khi khách không nhớ mã
        chuyến) — chỉ trả chuyến CHƯA hoàn thành/huỷ, mới nhất trước."""
        matches = [
            self.bookings_by_id[booking_id]
            for booking_id in reversed(self._order)
            if self.bookings_by_id[booking_id].get("phone_number") == phone_number
            and self.bookings_by_id[booking_id].get("status") not in {"CANCELLED", "COMPLETED"}
        ]
        return matches[:limit]
