"""Persist explicit pickup schedules on durable bookings."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_scheduled_booking_schedule"
down_revision: str | None = "0008_runtime_settings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    # P-160's booking is the durable ride request. `trips` is created later,
    # when dispatch state is initialized, so schedule belongs on bookings.
    op.add_column("bookings", sa.Column("schedule_json", _JSON, nullable=True))

    # JSON null (and older rows without a value) means an immediate ride. Only
    # future pickups need to participate in dispatch-by-time lookups.
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX ix_bookings_scheduled_at ON bookings "
            "(((schedule_json ->> 'atEpochMs')::BIGINT)) "
            "WHERE schedule_json ->> 'atEpochMs' IS NOT NULL"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX ix_bookings_scheduled_at")
    op.drop_column("bookings", "schedule_json")
