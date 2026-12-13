"""Bookings created from quotes, with idempotency and cancellation."""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select

from src.backend.db.models import (
    Booking,
    FareQuote,
    IdempotencyRecord,
    OutboxEvent,
)
from src.backend.repositories.persistence.common import _as_utc, _iso, _RepositoryBase

logger = logging.getLogger("src.backend.repositories.persistence_repository")


def _booking_dict(row: Booking) -> dict[str, object]:
    return {
        "booking_id": row.id,
        "session_id": row.session_id,
        "user_id": row.user_id,
        "quote_id": row.quote_id,
        "status": row.status,
        "estimated_fare": row.estimated_fare,
        "quoted_fare_amount": row.quoted_fare_amount,
        "currency": row.currency,
        "eta_minutes": row.eta_minutes,
        "pickup": row.pickup,
        "destination": row.destination,
        "schedule": row.schedule,
        "vehicle_type": row.vehicle_type,
        "pricing_version": row.pricing_version,
        "pricing_snapshot": row.pricing_snapshot,
        "route_snapshot": row.route_snapshot,
        "promotion_snapshot": row.promotion_snapshot,
        "quote_context_hash": row.quote_context_hash,
        "created_at": _iso(row.created_at),
        "cancelled_at": _iso(row.cancelled_at),
    }


class BookingRepositoryMixin(_RepositoryBase):
    async def create_booking_from_quote(
        self,
        *,
        quote_id: str,
        user_id: str,
        session_id: str,
        idempotency_key: str,
        request_hash: str,
        pickup: dict | None,
        destination: dict | None,
        schedule: dict | None,
        eta_minutes: int | None,
        pickup_place_id: str | None = None,
        destination_place_id: str | None = None,
        vehicle_type: str | None = None,
        quote_verifier: Callable[[dict[str, object]], Awaitable[None]] | None = None,
    ) -> dict[str, object]:
        now = datetime.now(UTC)
        transaction_started = time.perf_counter()
        async with self.factory() as db, db.begin():
            stage_started = time.perf_counter()
            previous = await db.get(
                IdempotencyRecord, {"scope": "CREATE_BOOKING", "idempotency_key": idempotency_key}, with_for_update=True
            )
            logger.info(
                "[PERF-BOOKING] stage=repository.create_booking.idempotency_lookup session_id=%s duration_ms=%.3f result=%s",
                session_id,
                (time.perf_counter() - stage_started) * 1000,
                "hit" if previous is not None else "miss",
            )
            stage_started = time.perf_counter()
            quote = (
                await db.execute(select(FareQuote).where(FareQuote.id == quote_id).with_for_update())
            ).scalar_one_or_none()
            logger.info(
                "[PERF-BOOKING] stage=repository.create_booking.quote_lock session_id=%s duration_ms=%.3f result=%s",
                session_id,
                (time.perf_counter() - stage_started) * 1000,
                "ok" if quote is not None else "missing",
            )
            if quote is None:
                raise ValueError("QUOTE_NOT_FOUND")
            if quote_verifier is not None:
                await quote_verifier(self._quote_dict(quote))
            expected = {
                "pickup_place_id": pickup_place_id,
                "destination_place_id": destination_place_id,
                "vehicle_type": vehicle_type,
            }
            for field, value in expected.items():
                if value is not None and str(value) != str(getattr(quote, field)):
                    raise ValueError("QUOTE_CONTEXT_MISMATCH")
            if previous is not None:
                if previous.request_hash != request_hash:
                    raise ValueError("IDEMPOTENCY_KEY_REUSED")
                if previous.response_snapshot:
                    return {**previous.response_snapshot, "status": "ALREADY_CREATED"}
            if quote.user_id != user_id or quote.session_id != session_id:
                raise ValueError("QUOTE_OWNERSHIP_MISMATCH")
            if _as_utc(quote.expires_at) <= now:
                quote.status = "EXPIRED"
                raise ValueError("QUOTE_EXPIRED")
            if quote.status == "CONSUMED" and quote.consumed_by_booking_id:
                existing = await db.get(Booking, quote.consumed_by_booking_id)
                if existing:
                    return {**_booking_dict(existing), "status": "ALREADY_CREATED"}
            if quote.status != "ISSUED":
                raise ValueError("QUOTE_NOT_USABLE")
            booking = Booking(
                id=f"book_{uuid4().hex[:8]}",
                session_id=session_id,
                user_id=user_id,
                quote_id=quote.id,
                idempotency_key=idempotency_key,
                pickup=pickup,
                destination=destination,
                schedule=schedule,
                vehicle_type=quote.vehicle_type,
                status="SEARCHING_DRIVER",
                estimated_fare=quote.total_amount,
                quoted_fare_amount=quote.total_amount,
                currency=quote.currency,
                eta_minutes=eta_minutes
                if eta_minutes is not None
                else int(int(quote.route_snapshot["duration_seconds"]) / 60),
                pricing_version=quote.pricing_snapshot.get("pricing_version"),
                pricing_snapshot=quote.pricing_snapshot,
                route_snapshot=quote.route_snapshot,
                promotion_snapshot=quote.promotion_snapshot,
                quote_context_hash=quote.context_hash,
                confirmed_at=now,
            )
            db.add(booking)
            response = _booking_dict(booking)
            record = previous or IdempotencyRecord(
                scope="CREATE_BOOKING",
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                status="COMPLETED",
                expires_at=now + timedelta(hours=24),
            )
            record.resource_type, record.resource_id, record.response_snapshot = "BOOKING", booking.id, response
            if previous is None:
                db.add(record)
            quote.status, quote.consumed_at, quote.consumed_by_booking_id = "CONSUMED", now, booking.id
            db.add(
                OutboxEvent(
                    aggregate_type="BOOKING",
                    aggregate_id=booking.id,
                    event_type="BOOKING_CREATED",
                    payload={"booking_id": booking.id, "quote_id": quote.id},
                )
            )
            stage_started = time.perf_counter()
            await db.flush()
            logger.info(
                "[PERF-BOOKING] stage=repository.create_booking.flush session_id=%s duration_ms=%.3f result=ok",
                session_id,
                (time.perf_counter() - stage_started) * 1000,
            )
            result = _booking_dict(booking)
        logger.info(
            "[PERF-BOOKING] stage=repository.create_booking.transaction_total session_id=%s duration_ms=%.3f result=created",
            session_id,
            (time.perf_counter() - transaction_started) * 1000,
        )
        return result

    async def booking(self, booking_id: str) -> dict[str, object] | None:
        async with self.factory() as db:
            row = await db.get(Booking, booking_id)
            return _booking_dict(row) if row else None

    async def bookings_for_user(self, user_id: str) -> list[dict[str, object]]:
        async with self.factory() as db:
            rows = (
                (
                    await db.execute(
                        select(Booking).where(Booking.user_id == user_id).order_by(Booking.created_at.desc())
                    )
                )
                .scalars()
                .all()
            )
            return [_booking_dict(row) for row in rows]

    async def cancel_booking(
        self, booking_id: str, user_id: str | None, idempotency_key: str
    ) -> dict[str, object] | None:
        now = datetime.now(UTC)
        request_hash = hashlib.sha256(f"{booking_id}:{user_id}".encode()).hexdigest()
        async with self.factory() as db, db.begin():
            previous = await db.get(
                IdempotencyRecord, {"scope": "CANCEL_BOOKING", "idempotency_key": idempotency_key}, with_for_update=True
            )
            if previous is not None:
                if previous.request_hash != request_hash:
                    raise ValueError("IDEMPOTENCY_KEY_REUSED")
                return previous.response_snapshot
            row = (
                await db.execute(select(Booking).where(Booking.id == booking_id).with_for_update())
            ).scalar_one_or_none()
            if row is None or (user_id is not None and row.user_id != user_id):
                return None
            row.status, row.cancelled_at = "CANCELLED", now
            response = _booking_dict(row)
            db.add(
                IdempotencyRecord(
                    scope="CANCEL_BOOKING",
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    status="COMPLETED",
                    resource_type="BOOKING",
                    resource_id=row.id,
                    response_snapshot=response,
                    expires_at=now + timedelta(hours=24),
                )
            )
            db.add(
                OutboxEvent(
                    aggregate_type="BOOKING",
                    aggregate_id=row.id,
                    event_type="BOOKING_CANCELLED",
                    payload={"booking_id": row.id},
                )
            )
            return response
