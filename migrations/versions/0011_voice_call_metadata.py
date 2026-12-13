"""Store metadata for human voice sessions without signaling or media."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_voice_call_metadata"
down_revision: str | None = "0010_call_resolution_records"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BIGINT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "voice_calls",
        sa.Column("id", _BIGINT_PK, primary_key=True, autoincrement=True),
        sa.Column(
            "call_id",
            sa.String(length=32),
            sa.ForeignKey("calls.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "queue_entry_id",
            sa.String(length=32),
            sa.ForeignKey("handoffs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("initiated_by", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        # The ViOla voice-call domain uses epoch milliseconds for these values.
        sa.Column("started_at", sa.BigInteger(), nullable=False),
        sa.Column("connected_at", sa.BigInteger(), nullable=True),
        sa.Column("ended_at", sa.BigInteger(), nullable=True),
        sa.Column("end_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("initiated_by IN ('customer', 'operator')", name="ck_voice_calls_initiated_by"),
        sa.CheckConstraint(
            "status IN ('IDLE', 'RINGING', 'CONNECTING', 'CONNECTED', 'RECONNECTING', 'ENDED', 'FAILED')",
            name="ck_voice_calls_status",
        ),
    )
    op.create_index("ix_voice_calls_call_started", "voice_calls", ["call_id", "started_at"])

    if op.get_bind().dialect.name == "postgresql":
        bind = op.get_bind()
        data_api_roles = {
            row[0]
            for row in bind.execute(
                sa.text("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
            )
        }
        op.execute('ALTER TABLE public."voice_calls" ENABLE ROW LEVEL SECURITY')
        for role in data_api_roles:
            op.execute(sa.text(f'REVOKE ALL ON TABLE public."voice_calls" FROM "{role}"'))


def downgrade() -> None:
    op.drop_index("ix_voice_calls_call_started", table_name="voice_calls")
    op.drop_table("voice_calls")
