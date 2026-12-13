"""Persist ViOla call and operator resolution history."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_call_resolution_records"
down_revision: str | None = "0009_scheduled_booking_schedule"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_BIGINT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade() -> None:
    # The agent's handoff context and the operator's actual outcome answer
    # different questions. Keep the operator's booking snapshot separately.
    op.add_column("handoffs", sa.Column("outcome_json", _JSON, nullable=True))

    # `calls` already exists in P-160 but was only a lifecycle stub. These
    # fields map ViOla's call log and keep operator resolution separate from
    # the reason the agent escalated.
    op.add_column("calls", sa.Column("outcome", sa.String(length=20), nullable=True))
    op.add_column("calls", sa.Column("handoff_reason", sa.String(length=64), nullable=True))
    op.add_column(
        "calls",
        sa.Column("recording_available", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("calls", sa.Column("resolution_reason", sa.String(length=32), nullable=True))
    op.add_column("calls", sa.Column("resolution_note", sa.Text(), nullable=True))
    op.add_column("calls", sa.Column("handled_by", sa.Text(), nullable=True))
    op.execute("CREATE INDEX ix_calls_started ON calls (started_at DESC)")

    call_checks = (
        (
            "ck_calls_outcome",
            "outcome IS NULL OR outcome IN ('AI_COMPLETED', 'HITL_COMPLETED', 'FAILED')",
        ),
        (
            "ck_calls_handoff_reason",
            "handoff_reason IS NULL OR handoff_reason IN "
            "('LOW_STT_CONFIDENCE', 'LOW_INTENT_CONFIDENCE', 'REPEATED_RECOGNITION_FAILURE', "
            "'ADDRESS_DISAMBIGUATION_EXHAUSTED', 'TOOL_FAILURE', 'UNSUPPORTED_REQUEST', "
            "'CUSTOMER_REQUESTED', 'SUSPECTED_INJECTION', 'TURN_LIMIT_EXCEEDED')",
        ),
        (
            "ck_calls_resolution_reason",
            "resolution_reason IS NULL OR resolution_reason IN "
            "('CUSTOMER_LEFT', 'NO_RIDE_NEEDED', 'OTHER')",
        ),
    )
    # Keep the legacy operator-console values valid while the existing console
    # transitions to ViOla's canonical CUSTOMER_LEFT / NO_RIDE_NEEDED / OTHER.
    handoff_check = (
        "ck_handoffs_resolution_reason",
        "resolution_reason IS NULL OR resolution_reason IN "
        "('CUSTOMER_LEFT', 'NO_RIDE_NEEDED', 'OTHER', 'BOOKED', 'ANSWERED', 'ESCALATED')",
    )
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("calls") as batch:
            for name, expression in call_checks:
                batch.create_check_constraint(name, expression)
        with op.batch_alter_table("handoffs") as batch:
            batch.create_check_constraint(*handoff_check)
    else:
        for name, expression in call_checks:
            op.create_check_constraint(name, "calls", expression)
        op.create_check_constraint(handoff_check[0], "handoffs", handoff_check[1])

    op.create_table(
        "call_transcripts",
        sa.Column("id", _BIGINT_PK, primary_key=True, autoincrement=True),
        sa.Column(
            "call_id",
            sa.String(length=32),
            sa.ForeignKey("calls.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("entry_id", sa.Text(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("text_redacted", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.BigInteger(), nullable=False),
        sa.Column("is_final", sa.Boolean(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.UniqueConstraint("call_id", "entry_id", name="uq_call_transcripts_call_entry"),
        sa.CheckConstraint("role IN ('agent', 'customer', 'operator', 'system')", name="ck_call_transcripts_role"),
    )
    op.create_index("ix_call_transcripts_call", "call_transcripts", ["call_id", "occurred_at", "id"])

    if op.get_bind().dialect.name == "postgresql":
        bind = op.get_bind()
        data_api_roles = {
            row[0]
            for row in bind.execute(
                sa.text("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
            )
        }
        op.execute('ALTER TABLE public."call_transcripts" ENABLE ROW LEVEL SECURITY')
        for role in data_api_roles:
            op.execute(sa.text(f'REVOKE ALL ON TABLE public."call_transcripts" FROM "{role}"'))


def downgrade() -> None:
    op.drop_index("ix_call_transcripts_call", table_name="call_transcripts")
    op.drop_table("call_transcripts")
    op.drop_index("ix_calls_started", table_name="calls")
    call_constraint_names = (
        "ck_calls_resolution_reason",
        "ck_calls_handoff_reason",
        "ck_calls_outcome",
    )
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("handoffs") as batch:
            batch.drop_constraint("ck_handoffs_resolution_reason", type_="check")
        with op.batch_alter_table("calls") as batch:
            for name in call_constraint_names:
                batch.drop_constraint(name, type_="check")
    else:
        op.drop_constraint("ck_handoffs_resolution_reason", "handoffs", type_="check")
        for name in call_constraint_names:
            op.drop_constraint(name, "calls", type_="check")
    for column in (
        "handled_by",
        "resolution_note",
        "resolution_reason",
        "recording_available",
        "handoff_reason",
        "outcome",
    ):
        op.drop_column("calls", column)
    op.drop_column("handoffs", "outcome_json")
