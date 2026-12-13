"""Pricing catalog versions and fare quotes."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.backend.db.models import (
    FareQuote,
    PricingCatalogVersion,
)
from src.backend.repositories.persistence.common import _iso, _RepositoryBase


class QuoteRepositoryMixin(_RepositoryBase):
    async def ensure_pricing_catalog(self, snapshot: Mapping[str, Any]) -> PricingCatalogVersion:
        version, region = str(snapshot["version"]), str(snapshot["region"])
        try:
            async with self.factory() as db, db.begin():
                row = (
                    await db.execute(
                        select(PricingCatalogVersion).where(
                            PricingCatalogVersion.version == version,
                            PricingCatalogVersion.region == region,
                        )
                    )
                ).scalar_one_or_none()
                if row is not None:
                    if row.source_sha256 != snapshot["source_sha256"]:
                        raise ValueError("PRICING_VERSION_IMMUTABILITY_VIOLATION")
                    return row
                effective = datetime.fromisoformat(str(snapshot["effective_from"]))
                if effective.tzinfo is None:
                    effective = effective.replace(tzinfo=UTC)
                row = PricingCatalogVersion(
                    id=f"pcv_{uuid4().hex[:16]}",
                    version=version,
                    region=region,
                    currency=str(snapshot["currency"]),
                    status=str(snapshot["status"]),
                    effective_from=effective,
                    source_sha256=str(snapshot["source_sha256"]),
                    catalog_snapshot=dict(snapshot),
                    approved_by=str(snapshot.get("approver") or "UNVERIFIED"),
                )
                db.add(row)
                await db.flush()
                return row
        except IntegrityError:
            # A concurrent quote may have inserted this immutable version first.
            async with self.factory() as retry_db:
                row = (
                    await retry_db.execute(
                        select(PricingCatalogVersion).where(
                            PricingCatalogVersion.version == version,
                            PricingCatalogVersion.region == region,
                        )
                    )
                ).scalar_one()
                if row.source_sha256 != snapshot["source_sha256"]:
                    raise ValueError("PRICING_VERSION_IMMUTABILITY_VIOLATION")
                return row

    async def create_quote(self, values: Mapping[str, Any]) -> dict[str, object]:
        row = FareQuote(**values)
        async with self.factory() as db, db.begin():
            db.add(row)
            await db.flush()
        return self._quote_dict(row)

    async def get_quote(self, quote_id: str) -> dict[str, object] | None:
        async with self.factory() as db:
            row = await db.get(FareQuote, quote_id)
            return self._quote_dict(row) if row else None

    @staticmethod
    def _quote_dict(row: FareQuote) -> dict[str, object]:
        return {
            "quote_id": row.id,
            "estimate_id": row.id,
            "user_id": row.user_id,
            "session_id": row.session_id,
            "pricing_catalog_id": row.pricing_catalog_id,
            "pickup_place_id": row.pickup_place_id,
            "destination_place_id": row.destination_place_id,
            "vehicle_type": row.vehicle_type,
            "route_snapshot": row.route_snapshot,
            "pricing_snapshot": row.pricing_snapshot,
            "promotion_snapshot": row.promotion_snapshot,
            "fare_breakdown": {
                "base_fare": row.base_fare,
                "distance_fare": row.distance_fare,
                "time_fare": row.time_fare,
                "surcharge_amount": row.surcharge_amount,
                "discount_amount": row.discount_amount,
                "applied_surcharges": row.pricing_snapshot.get("applied_surcharges", []),
            },
            "fare_amount": row.total_amount,
            "currency": row.currency,
            "context_hash": row.context_hash,
            "signature": row.signature,
            "status": row.status,
            "issued_at": _iso(row.issued_at),
            "expires_at": _iso(row.expires_at),
        }
