"""Calls and trips."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, update

from src.backend.db.models import (
    Call,
    Trip,
)
from src.backend.repositories.persistence.common import _RepositoryBase


class TripRepositoryMixin(_RepositoryBase):
    async def create_call(self, *, session_id: str | None, customer_phone_hash: str) -> dict[str, object]:
        row = Call(
            id=f"call_{uuid4().hex[:8]}",
            session_id=session_id,
            customer_phone_hash=customer_phone_hash,
            status="active",
        )
        async with self.factory() as db, db.begin():
            db.add(row)
        return {"call_id": row.id, "session_id": row.session_id, "status": row.status}

    async def get_or_create_trip(self, booking_id: str, defaults: Mapping[str, object]) -> dict[str, object]:
        async with self.factory() as db, db.begin():
            row = (
                await db.execute(select(Trip).where(Trip.booking_id == booking_id).with_for_update())
            ).scalar_one_or_none()
            if row is None:
                row = Trip(id=f"trip_{booking_id.removeprefix('book_')}", booking_id=booking_id, **defaults)
                db.add(row)
                await db.flush()
            return {
                "trip_id": row.id,
                "booking_id": row.booking_id,
                "status": row.status,
                "eta_minutes": row.eta_minutes,
                "driver_name": row.driver_name,
                "vehicle": row.vehicle,
                "license_plate": row.license_plate,
                "driver_rating": float(row.driver_rating) if row.driver_rating is not None else None,
                "driver_phone": row.driver_phone,
                "created_at": row.created_at,
            }

    async def update_trip(self, booking_id: str, *, status: str, eta_minutes: int) -> None:
        async with self.factory() as db, db.begin():
            await db.execute(
                update(Trip)
                .where(Trip.booking_id == booking_id)
                .values(status=status, eta_minutes=eta_minutes, updated_at=datetime.now(UTC))
            )
