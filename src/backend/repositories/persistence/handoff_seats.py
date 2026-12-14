"""Seat rules for the handoff queue: one operator, one open call.

The rules live in the SQL statements rather than in read-then-write code. Two consoles pressing
"accept" on the same call at the same moment is the ordinary case, and a check followed by a write
would let both through.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import case, exists, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.backend.db.models import Handoff
from src.backend.hitl.errors import HandoffConflictError, HandoffNotFoundError
from src.backend.repositories.persistence.common import _RepositoryBase

#: Statuses in which an operator is working the call, so it occupies their seat.
HELD = ("accepted", "connected")
OPEN = ("pending", "accepted", "connected")


class HandoffSeatMixin(_RepositoryBase):
    @staticmethod
    async def _serialise_seat(db: AsyncSession, operator_id: str) -> None:
        """Make concurrent accepts by one operator take turns.

        The NOT EXISTS below cannot see another transaction's uncommitted accept of a different row
        under Postgres READ COMMITTED, so two quick clicks on two rows could both pass. An advisory lock
        keyed on the operator closes that. SQLite serialises writers already.
        """
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:operator))"), {"operator": operator_id})

    async def accept_handoff(self, handoff_id: str, operator_id: str | None) -> dict[str, object]:
        """Give the call to this operator, or say exactly why not."""

        if not operator_id:
            raise HandoffConflictError("OPERATOR_REQUIRED", "Cần xác định tổng đài viên để nhận cuộc gọi.")
        async with self.factory() as db, db.begin():
            await self._serialise_seat(db, operator_id)
            held = aliased(Handoff)
            seat_is_free = ~exists().where(
                held.operator_id == operator_id,
                held.status.in_(HELD),
                # A call whose customer already hung up no longer occupies the seat.
                held.customer_left_at.is_(None),
            )
            result = await db.execute(
                update(Handoff)
                .where(Handoff.id == handoff_id, Handoff.status == "pending", seat_is_free)
                .values(status="accepted", operator_id=operator_id, accepted_at=datetime.now(UTC))
                .execution_options(synchronize_session=False)
            )
            if result.rowcount == 0:
                current = (
                    await db.execute(select(Handoff.status, Handoff.customer_left_at).where(Handoff.id == handoff_id))
                ).one_or_none()
                if current is None:
                    raise HandoffNotFoundError()
                status, customer_left_at = current
                if customer_left_at is not None:
                    raise HandoffConflictError("CUSTOMER_LEFT", "Khách đã rời cuộc gọi.")
                if status == "pending":
                    # The call was free, so what stopped the write was this seat already holding one.
                    raise HandoffConflictError(
                        "SEAT_BUSY", "Bạn đang xử lý một cuộc gọi khác. Kết thúc hoặc trả về hàng đợi trước đã."
                    )
                raise HandoffConflictError("ALREADY_TAKEN", "Cuộc gọi đã được tổng đài viên khác tiếp nhận.")
            row = (await db.execute(select(Handoff).where(Handoff.id == handoff_id))).scalar_one()
            return self._handoff_dict(row)

    async def release_handoff(self, handoff_id: str, operator_id: str) -> dict[str, object]:
        """Hand an accepted call back to the queue.

        Only before the operator has joined the room. Once they are connected the AI has been shut down,
        so returning the call to the queue would leave the customer with nobody; that call must be resolved.
        """

        async with self.factory() as db, db.begin():
            row = (
                await db.execute(select(Handoff).where(Handoff.id == handoff_id).with_for_update())
            ).scalar_one_or_none()
            if row is None:
                raise HandoffNotFoundError()
            if row.operator_id != operator_id:
                raise HandoffConflictError("NOT_YOUR_CALL", "Cuộc gọi đang do tổng đài viên khác xử lý.")
            if row.status == "connected":
                raise HandoffConflictError("ALREADY_CONNECTED", "Bạn đã vào phòng gọi. Hãy kết thúc cuộc gọi thay vì trả về hàng đợi.")
            if row.status != "accepted":
                raise HandoffConflictError("NOT_ACCEPTED", "Cuộc gọi chưa được tiếp nhận.")
            row.status, row.operator_id, row.accepted_at = "pending", None, None
            return self._handoff_dict(row)

    async def mark_customer_left(
        self, *, session_id: str | None = None, handoff_id: str | None = None
    ) -> list[dict[str, object]]:
        """The customer hung up. Returns the records that changed.

        A call still waiting in the queue is closed, since nobody is left to serve. A call an operator holds
        stays open so they can finish, but it stops occupying their seat. Both are written once: the
        ``customer_left_at IS NULL`` condition means a repeated notice cannot move the timestamp.
        """

        if (session_id is None) == (handoff_id is None):
            raise ValueError("pass exactly one of session_id or handoff_id")
        target = Handoff.session_id == session_id if session_id is not None else Handoff.id == handoff_id
        now = datetime.now(UTC)
        async with self.factory() as db, db.begin():
            closed = await db.execute(
                update(Handoff)
                .where(target, Handoff.status == "pending", Handoff.customer_left_at.is_(None))
                .values(status="failed", customer_left_at=now, resolved_at=now, resolution_reason="CUSTOMER_LEFT")
                .returning(Handoff.id)
            )
            left = await db.execute(
                update(Handoff)
                .where(target, Handoff.status.in_(HELD), Handoff.customer_left_at.is_(None))
                .values(customer_left_at=now)
                .returning(Handoff.id)
            )
            ids = [*closed.scalars().all(), *left.scalars().all()]
            if not ids:
                return []
            rows = (await db.execute(select(Handoff).where(Handoff.id.in_(ids)))).scalars().all()
            return [self._handoff_dict(row) for row in rows]

    async def cancel_waiting_handoff(self, *, session_id: str, note: str) -> list[dict[str, object]]:
        """The customer withdrew the request while nobody had taken it.

        Only a call still ``pending`` is closed. One an operator has accepted is theirs: it holds a seat,
        the operator may already be dialling in, and taking it away from under them is not the customer's
        call to make. An empty list therefore means "too late", not "nothing to do", and the caller says so.

        The reason is ``OTHER`` with a note rather than a new code, since the reason column is constrained
        and this is a closure no operator ever sees as work.
        """

        now = datetime.now(UTC)
        async with self.factory() as db, db.begin():
            closed = await db.execute(
                update(Handoff)
                .where(Handoff.session_id == session_id, Handoff.status == "pending")
                .values(status="failed", resolved_at=now, resolution_reason="OTHER", resolution_note=note)
                .returning(Handoff.id)
            )
            ids = list(closed.scalars().all())
            if not ids:
                return []
            rows = (await db.execute(select(Handoff).where(Handoff.id.in_(ids)))).scalars().all()
            return [self._handoff_dict(row) for row in rows]

    async def repair_seats(self) -> list[dict[str, object]]:
        """Put back every accepted call a seat holds beyond its first.

        A no-op unless the invariant is already broken, which makes it safe to run on every boot. The
        extra rows are real customers still waiting: the operator cannot work two, so they go back to
        the queue instead of being deleted. A call the operator has already joined is never touched; of the
        rest, the newest accept is kept as the one they are most likely actually talking to.
        """

        ranked = (
            select(
                Handoff.id.label("handoff_id"),
                func.row_number()
                .over(
                    partition_by=Handoff.operator_id,
                    order_by=(
                        case((Handoff.status == "connected", 0), else_=1),
                        Handoff.accepted_at.desc(),
                        Handoff.id.desc(),
                    ),
                )
                .label("rank"),
            )
            .where(
                Handoff.status.in_(HELD),
                Handoff.operator_id.is_not(None),
                Handoff.customer_left_at.is_(None),
            )
            .subquery()
        )
        async with self.factory() as db, db.begin():
            extras = select(ranked.c.handoff_id).where(ranked.c.rank > 1)
            result = await db.execute(
                update(Handoff)
                .where(Handoff.id.in_(extras), Handoff.status == "accepted")
                .values(status="pending", operator_id=None, accepted_at=None)
                .returning(Handoff.id)
                .execution_options(synchronize_session=False)
            )
            ids = list(result.scalars().all())
            if not ids:
                return []
            rows = (await db.execute(select(Handoff).where(Handoff.id.in_(ids)))).scalars().all()
            return [self._handoff_dict(row) for row in rows]

    async def list_queue(self, *, closed_limit: int = 20) -> list[dict[str, object]]:
        """Everything an operator console shows: all open calls, then the most recently closed ones."""

        async with self.factory() as db:
            open_rows = (
                await db.execute(
                    select(Handoff)
                    .where(Handoff.status.in_(OPEN))
                    .order_by(Handoff.priority.desc(), Handoff.created_at.desc(), Handoff.id.desc())
                )
            ).scalars().all()
            closed_rows = (
                await db.execute(
                    select(Handoff)
                    .where(Handoff.status.not_in(OPEN))
                    .order_by(Handoff.resolved_at.desc().nullslast(), Handoff.id.desc())
                    .limit(closed_limit)
                )
            ).scalars().all()
            return [self._handoff_dict(row) for row in [*open_rows, *closed_rows]]
