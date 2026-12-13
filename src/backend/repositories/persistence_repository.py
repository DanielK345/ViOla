"""Durable repository facade.

The implementation is split per aggregate under ``src/backend/repositories/persistence``;
this class only composes the mixins so existing imports and ``self.*`` calls keep working.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.backend.db.base import get_session_factory
from src.backend.repositories.persistence.auth import AuthRepositoryMixin
from src.backend.repositories.persistence.bookings import BookingRepositoryMixin
from src.backend.repositories.persistence.handoff_seats import HandoffSeatMixin
from src.backend.repositories.persistence.handoffs import HandoffRepositoryMixin
from src.backend.repositories.persistence.messages import MessageRepositoryMixin
from src.backend.repositories.persistence.quotes import QuoteRepositoryMixin
from src.backend.repositories.persistence.runtime_settings import RuntimeSettingsMixin
from src.backend.repositories.persistence.sessions import SessionRepositoryMixin
from src.backend.repositories.persistence.settings import SettingsRepositoryMixin
from src.backend.repositories.persistence.trips import TripRepositoryMixin
from src.backend.repositories.persistence.users import UserRepositoryMixin


class PersistenceRepository(
    UserRepositoryMixin,
    AuthRepositoryMixin,
    SessionRepositoryMixin,
    MessageRepositoryMixin,
    SettingsRepositoryMixin,
    HandoffRepositoryMixin,
    HandoffSeatMixin,
    TripRepositoryMixin,
    QuoteRepositoryMixin,
    BookingRepositoryMixin,
    RuntimeSettingsMixin,
):
    def __init__(self, factory: async_sessionmaker[AsyncSession] | None = None) -> None:
        self.factory = factory or get_session_factory()
