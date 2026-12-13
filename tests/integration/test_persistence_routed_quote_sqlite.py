from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.backend.config import Settings
from src.backend.db.base import Base
from src.backend.repositories.persistence_repository import PersistenceRepository
from src.backend.services.booking_service import BookingService
from src.backend.services.quote_service import QuoteService


@pytest.mark.asyncio
async def test_a_quote_priced_from_a_measured_route_is_stored_and_books_through_real_sql(tmp_path: Path) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{(tmp_path / 'routed.db').as_posix()}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    repository = PersistenceRepository(async_sessionmaker(engine, expire_on_commit=False))
    user = await repository.create_user(
        full_name="Routed Quote",
        phone="0900000002",
        password_hash="not-a-real-login",
        terms_version="t",
        privacy_version="p",
        source_sha256="b" * 64,
    )
    session = await repository.create_session(
        user_id=str(user["user_id"]), channel="WEB", device_id="d", phone="0900000002"
    )
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        QUOTE_SIGNING_KEY="quote-test-key-with-at-least-thirty-two-bytes",
        FIELD_ENCRYPTION_KEY="field-test-key-with-at-least-thirty-two-bytes",
    )
    quotes = QuoteService(repository=repository, settings=settings)
    common = {
        "user_id": str(user["user_id"]),
        "session_id": str(session["session_id"]),
        "pickup_place_id": "place_hanoi_a",
        "destination_place_id": "place_hanoi_b",
        "vehicle_type": "CAR_4",
    }

    routed = await quotes.issue_quote(
        **common, route_distance_km=12.3, route_duration_minutes=25, route_provider="goong"
    )
    deterministic = await quotes.issue_quote(**common)

    assert routed["route_snapshot"]["provider"] == "goong"
    assert routed["route_snapshot"]["distance_meters"] == 12_300
    assert routed["route_snapshot"]["provider_payload_version"] == "route-1"
    assert deterministic["route_snapshot"]["provider"] == "DETERMINISTIC_DEMO"  # the default path is untouched
    assert routed["fare_amount"] != deterministic["fare_amount"]

    booked = await BookingService(repository=repository, quote_service=quotes).create_booking_from_quote(
        {
            "quote_id": routed["quote_id"],
            "session_id": common["session_id"],
            "user_id": common["user_id"],
            "idempotency_key": "routed-1",
            "pickup_place_id": common["pickup_place_id"],
            "destination_place_id": common["destination_place_id"],
            "vehicle_type": "CAR_4",
        }
    )
    assert booked["quoted_fare_amount"] == routed["fare_amount"]
    assert booked["route_snapshot"] == routed["route_snapshot"]
    await engine.dispose()
