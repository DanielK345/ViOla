"""Access tokens and 2FA auth challenges."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, update

from src.backend.db.models import (
    AuthChallenge,
    AuthToken,
    User,
)
from src.backend.repositories.persistence.common import _as_utc, _RepositoryBase


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthRepositoryMixin(_RepositoryBase):
    async def issue_token(self, *, raw_token: str, user_id: str, session_id: str, expires_at: datetime) -> None:
        async with self.factory() as db, db.begin():
            db.add(
                AuthToken(
                    token=f"tok_{uuid4().hex[:28]}",
                    token_hash=_token_hash(raw_token),
                    user_id=user_id,
                    session_id=session_id,
                    expires_at=expires_at,
                )
            )

    async def user_for_token(self, raw_token: str) -> dict[str, object] | None:
        now = datetime.now(UTC)
        async with self.factory() as db, db.begin():
            token = (
                await db.execute(
                    select(AuthToken).where(
                        AuthToken.token_hash == _token_hash(raw_token),
                        AuthToken.expires_at > now,
                        AuthToken.revoked_at.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if token is None:
                return None
            token.last_used_at = now
            user = await db.get(User, token.user_id)
            return await self._with_acceptance(db, user)

    async def session_for_token(self, raw_token: str) -> str | None:
        now = datetime.now(UTC)
        async with self.factory() as db:
            return (
                await db.execute(
                    select(AuthToken.session_id).where(
                        AuthToken.token_hash == _token_hash(raw_token),
                        AuthToken.expires_at > now,
                        AuthToken.revoked_at.is_(None),
                    )
                )
            ).scalar_one_or_none()

    async def bind_token_session(self, raw_token: str, session_id: str) -> None:
        async with self.factory() as db, db.begin():
            result = await db.execute(
                update(AuthToken)
                .where(AuthToken.token_hash == _token_hash(raw_token), AuthToken.revoked_at.is_(None))
                .values(session_id=session_id)
            )
            if result.rowcount != 1:
                raise ValueError("Token không hợp lệ")

    async def create_auth_challenge(self, *, raw_token: str, user_id: str, expires_at: datetime) -> None:
        async with self.factory() as db, db.begin():
            db.add(
                AuthChallenge(
                    id=f"ach_{uuid4().hex[:16]}",
                    challenge_token_hash=_token_hash(raw_token),
                    user_id=user_id,
                    purpose="LOGIN_2FA",
                    expires_at=expires_at,
                )
            )

    async def auth_challenge_user(self, raw_token: str) -> dict[str, object] | None:
        now = datetime.now(UTC)
        async with self.factory() as db:
            row = (
                await db.execute(
                    select(AuthChallenge).where(
                        AuthChallenge.challenge_token_hash == _token_hash(raw_token),
                        AuthChallenge.consumed_at.is_(None),
                        AuthChallenge.expires_at > now,
                    )
                )
            ).scalar_one_or_none()
            return await self._with_acceptance(db, await db.get(User, row.user_id)) if row else None

    async def consume_auth_challenge(self, raw_token: str) -> dict[str, object] | None:
        now = datetime.now(UTC)
        async with self.factory() as db, db.begin():
            row = (
                await db.execute(
                    select(AuthChallenge)
                    .where(
                        AuthChallenge.challenge_token_hash == _token_hash(raw_token),
                        AuthChallenge.consumed_at.is_(None),
                    )
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if row is None or _as_utc(row.expires_at) <= now:
                return None
            row.consumed_at = now
            return await self._with_acceptance(db, await db.get(User, row.user_id))
