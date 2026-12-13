"""Per-user settings."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

from src.backend.db.models import (
    UserSetting,
)
from src.backend.repositories.persistence.common import _RepositoryBase


class SettingsRepositoryMixin(_RepositoryBase):
    async def get_settings(self, user_id: str) -> dict[str, object]:
        async with self.factory() as db:
            row = await db.get(UserSetting, user_id)
            if row is None:
                return {
                    "push_notifications": True,
                    "email_notifications": False,
                    "sms_notifications": True,
                    "language": "vi",
                    "theme": "light",
                }
            return {
                "push_notifications": row.push_notifications,
                "email_notifications": row.email_notifications,
                "sms_notifications": row.sms_notifications,
                "language": row.language,
                "theme": row.theme,
            }

    async def update_settings(self, user_id: str, values: Mapping[str, object]) -> dict[str, object]:
        clean = {
            key: value
            for key, value in values.items()
            if value is not None
            and key in {"push_notifications", "email_notifications", "sms_notifications", "language", "theme"}
        }
        async with self.factory() as db, db.begin():
            row = await db.get(UserSetting, user_id, with_for_update=True)
            if row is None:
                row = UserSetting(user_id=user_id, **clean)
                db.add(row)
            else:
                for key, value in clean.items():
                    setattr(row, key, value)
                row.updated_at = datetime.now(UTC)
            await db.flush()
            return {
                "push_notifications": row.push_notifications,
                "email_notifications": row.email_notifications,
                "sms_notifications": row.sms_notifications,
                "language": row.language,
                "theme": row.theme,
            }
