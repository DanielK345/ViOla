"""User accounts and policy acceptance."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.backend.db.models import (
    PolicyAcceptance,
    User,
)
from src.backend.repositories.persistence.common import _RepositoryBase

logger = logging.getLogger("src.backend.repositories.persistence_repository")


def _user_dict(user: User, acceptance: PolicyAcceptance | None = None) -> dict[str, object]:
    result: dict[str, object] = {
        "user_id": user.id,
        "full_name": user.full_name,
        "phone": user.phone,
        "password_hash": user.password_hash,
        "role": user.role,
        "two_factor_enabled": user.two_factor_enabled,
        "totp_secret_ciphertext": user.totp_secret_ciphertext,
        "totp_pending_secret_ciphertext": user.totp_pending_secret_ciphertext,
    }
    if acceptance is not None:
        result["policy_acceptance"] = {
            "terms_version": acceptance.terms_version,
            "privacy_version": acceptance.privacy_version,
            "accepted_at": acceptance.accepted_at.isoformat(),
            "source_sha256": acceptance.source_sha256,
        }
    return result


class UserRepositoryMixin(_RepositoryBase):
    async def ensure_voice_guest(self, phone: str) -> dict[str, object]:
        try:
            async with self.factory() as db, db.begin():
                existing = (await db.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
                if existing is not None:
                    return _user_dict(existing)
                row = User(
                    id=f"guest_{uuid4().hex[:10]}",
                    full_name="Khách gọi ViOla",
                    phone=phone,
                    password_hash="LOGIN_DISABLED",
                    role="GUEST",
                )
                db.add(row)
                await db.flush()
                return _user_dict(row)
        except IntegrityError:
            # A concurrent call may have inserted the same unique phone first.
            async with self.factory() as retry_db:
                found = (await retry_db.execute(select(User).where(User.phone == phone))).scalar_one()
                return _user_dict(found)

    async def create_user(
        self,
        *,
        full_name: str,
        phone: str,
        password_hash: str,
        terms_version: str,
        privacy_version: str,
        source_sha256: str,
        role: str = "CUSTOMER",
    ) -> dict[str, object]:
        async with self.factory() as db, db.begin():
            user = User(
                id=f"usr_{uuid4().hex[:10]}",
                full_name=full_name,
                phone=phone,
                password_hash=password_hash,
                role=role,
            )
            # Flush the FK parent first. PolicyAcceptance intentionally stores only
            # user_id and has no ORM relationship to this transient User object, so
            # add_all() does not guarantee the dependency order on PostgreSQL.
            db.add(user)
            try:
                await db.flush()
            except IntegrityError as exc:
                sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
                if sqlstate == "23505":
                    raise ValueError("Số điện thoại đã được đăng ký") from exc
                logger.warning("User insert failed sqlstate=%s error_type=%s", sqlstate, type(exc.orig).__name__)
                raise ValueError("Không thể tạo tài khoản do dữ liệu người dùng không hợp lệ") from exc

            acceptance = PolicyAcceptance(
                id=f"pa_{uuid4().hex[:16]}",
                user_id=user.id,
                terms_version=terms_version,
                privacy_version=privacy_version,
                source_sha256=source_sha256,
                acceptance_channel="WEB",
            )
            db.add(acceptance)
            try:
                await db.flush()
            except IntegrityError as exc:
                sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
                logger.warning(
                    "Policy acceptance insert failed sqlstate=%s error_type=%s",
                    sqlstate,
                    type(exc.orig).__name__,
                )
                raise ValueError("Không thể lưu xác nhận điều khoản sử dụng") from exc
            await db.refresh(acceptance)
            return _user_dict(user, acceptance)

    async def user_by_phone(self, phone: str) -> dict[str, object] | None:
        async with self.factory() as db:
            row = (await db.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
            return await self._with_acceptance(db, row)

    async def user_by_id(self, user_id: str) -> dict[str, object] | None:
        async with self.factory() as db:
            row = await db.get(User, user_id)
            return await self._with_acceptance(db, row)

    @staticmethod
    async def _with_acceptance(db: AsyncSession, user: User | None) -> dict[str, object] | None:
        if user is None:
            return None
        acceptance = (
            await db.execute(
                select(PolicyAcceptance)
                .where(PolicyAcceptance.user_id == user.id, PolicyAcceptance.withdrawn_at.is_(None))
                .order_by(PolicyAcceptance.accepted_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        return _user_dict(user, acceptance)

    async def update_user_security(self, user_id: str, **updates: object) -> None:
        async with self.factory() as db, db.begin():
            await db.execute(update(User).where(User.id == user_id).values(**updates, updated_at=datetime.now(UTC)))
