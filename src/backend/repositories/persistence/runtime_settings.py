"""Admin-editable runtime settings with optimistic versions and an audit trail."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from src.backend.db.models import RuntimeSetting, RuntimeSettingAudit


class SettingVersionConflictError(Exception):
    """Someone else changed the setting since the caller read it."""

    def __init__(self, current_version: int) -> None:
        super().__init__(f"setting is at version {current_version}")
        self.current_version = current_version


class RuntimeSettingsMixin:
    factory: Any

    async def get_runtime_setting(self, key: str) -> dict[str, Any] | None:
        async with self.factory() as db:
            row = await db.get(RuntimeSetting, key)
            return (
                None
                if row is None
                else {
                    "value": dict(row.value),
                    "version": row.version,
                    "updated_by": row.updated_by,
                    "updated_at": row.updated_at,
                }
            )

    async def put_runtime_setting(
        self, key: str, value: dict[str, Any], *, expected_version: int, updated_by: str
    ) -> dict[str, Any]:
        """Write ``value`` only if the stored version is still ``expected_version`` (0 means "not stored yet")."""

        async with self.factory() as db, db.begin():
            row = await db.get(RuntimeSetting, key, with_for_update=True)
            current = 0 if row is None else row.version
            if current != expected_version:
                raise SettingVersionConflictError(current)
            old = None if row is None else dict(row.value)
            if row is None:
                row = RuntimeSetting(key=key, value=value, version=1, updated_by=updated_by)
                db.add(row)
            else:
                row.value, row.version, row.updated_by = value, current + 1, updated_by
            db.add(
                RuntimeSettingAudit(key=key, version=current + 1, old_value=old, new_value=value, updated_by=updated_by)
            )
            await db.flush()
            return {"value": dict(row.value), "version": row.version, "updated_by": row.updated_by}

    async def list_runtime_setting_audit(self, key: str, *, limit: int = 50) -> list[dict[str, Any]]:
        async with self.factory() as db:
            rows = (
                (
                    await db.execute(
                        select(RuntimeSettingAudit)
                        .where(RuntimeSettingAudit.key == key)
                        .order_by(RuntimeSettingAudit.id.desc())
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )
            return [
                {
                    "version": row.version,
                    "old_value": row.old_value,
                    "new_value": row.new_value,
                    "updated_by": row.updated_by,
                    "created_at": row.created_at,
                }
                for row in rows
            ]
