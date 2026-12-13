"""Shared base and helpers for the persistence repository mixins."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class _RepositoryBase:
    """Holds the async session factory shared by every aggregate mixin."""

    factory: async_sessionmaker[AsyncSession]


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
