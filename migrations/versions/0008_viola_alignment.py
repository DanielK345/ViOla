"""ViOla alignment: seat rules, scheduled pickups, call history and voice-call metadata.

Squashes four revisions that were never released (handoff seat rules, booking
schedule, call resolution records, voice call metadata) into one step.
ViOla's own SQL migrations 006-011 cover the same ground; this is the P-160
equivalent on the existing tables (`bookings` holds the ride request, `calls`
the call log, `handoffs` the operator queue).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_viola_alignment"
down_revision: str | None = "0007_livekit_handoff_room"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_BIGINT_PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

_CALL_CHECKS = (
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
        "resolution_reason IS NULL OR resolution_reason IN ('CUSTOMER_LEFT', 'NO_RIDE_NEEDED', 'OTHER')",
    ),
)
# The operator console may still send the legacy reasons while it moves to ViOla's canonical three.
_HANDOFF_CHECK = (
    "ck_handoffs_resolution_reason",
    "resolution_reason IS NULL OR resolution_reason IN "
    "('CUSTOMER_LEFT', 'NO_RIDE_NEEDED', 'OTHER', 'BOOKED', 'ANSWERED', 'ESCALATED')",
)


def _lock_down_data_api(table: str) -> None:
    """Supabase exposes `public` through its Data API; these tables are server-only."""
    if op.get_bind().dialect.name != "postgresql":
        return
    roles = {
        row[0]
        for row in op.get_bind().execute(
            sa.text("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
        )
    }
    op.execute(f'ALTER TABLE public."{table}" ENABLE ROW LEVEL SECURITY')
    for role in roles:
        op.execute(sa.text(f'REVOKE ALL ON TABLE public."{table}" FROM "{role}"'))


def upgrade() -> None:
    # Seat rules: "does this operator already hold an open call?" is asked on every accept.
    op.add_column("handoffs", sa.Column("customer_left_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("handoffs", sa.Column("resolution_reason", sa.String(length=32), nullable=True))
    op.add_column("handoffs", sa.Column("resolution_note", sa.Text(), nullable=True))
    op.create_index("ix_handoffs_operator_status", "handoffs", ["operator_id", "status"])

    # The agent's handoff context and the operator's outcome answer different questions.
    op.add_column("handoffs", sa.Column("outcome_json", _JSON, nullable=True))

    # Scheduled pickups live on the booking. JSON null means "now", so only future pickups are indexed.
    op.add_column("bookings", sa.Column("schedule_json", _JSON, nullable=True))
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX ix_bookings_scheduled_at ON bookings "
            "(((schedule_json ->> 'atEpochMs')::BIGINT)) "
            "WHERE schedule_json ->> 'atEpochMs' IS NOT NULL"
        )

    # ViOla's call log on top of the lifecycle `calls` table.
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
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("calls") as batch:
            for name, expression in _CALL_CHECKS:
                batch.create_check_constraint(name, expression)
        with op.batch_alter_table("handoffs") as batch:
            batch.create_check_constraint(*_HANDOFF_CHECK)
    else:
        for name, expression in _CALL_CHECKS:
            op.create_check_constraint(name, "calls", expression)
        op.create_check_constraint(_HANDOFF_CHECK[0], "handoffs", _HANDOFF_CHECK[1])

    op.create_table(
        "call_transcripts",
        sa.Column("id", _BIGINT_PK, primary_key=True, autoincrement=True),
        sa.Column("call_id", sa.String(length=32), sa.ForeignKey("calls.id", ondelete="CASCADE"), nullable=False),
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
    _lock_down_data_api("call_transcripts")

    # Metadata of human voice sessions; signalling and media live in the LiveKit room.
    op.create_table(
        "voice_calls",
        sa.Column("id", _BIGINT_PK, primary_key=True, autoincrement=True),
        sa.Column("call_id", sa.String(length=32), sa.ForeignKey("calls.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "queue_entry_id",
            sa.String(length=32),
            sa.ForeignKey("handoffs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("initiated_by", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        # ViOla's voice-call domain uses epoch milliseconds for these values.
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
    _lock_down_data_api("voice_calls")


def downgrade() -> None:
    op.drop_index("ix_voice_calls_call_started", table_name="voice_calls")
    op.drop_table("voice_calls")

    op.drop_index("ix_call_transcripts_call", table_name="call_transcripts")
    op.drop_table("call_transcripts")

    op.drop_index("ix_calls_started", table_name="calls")
    call_constraints = tuple(name for name, _ in reversed(_CALL_CHECKS))
    if op.get_bind().dialect.name == "sqlite":
        with op.batch_alter_table("handoffs") as batch:
            batch.drop_constraint(_HANDOFF_CHECK[0], type_="check")
        with op.batch_alter_table("calls") as batch:
            for name in call_constraints:
                batch.drop_constraint(name, type_="check")
    else:
        op.drop_constraint(_HANDOFF_CHECK[0], "handoffs", type_="check")
        for name in call_constraints:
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

    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX ix_bookings_scheduled_at")
    op.drop_column("bookings", "schedule_json")

    op.drop_column("handoffs", "outcome_json")
    op.drop_index("ix_handoffs_operator_status", table_name="handoffs")
    op.drop_column("handoffs", "resolution_note")
    op.drop_column("handoffs", "resolution_reason")
    op.drop_column("handoffs", "customer_left_at")
