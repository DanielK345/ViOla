"""handoff seat rules: customer_left_at and resolution reason"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_handoff_seat_rules"
down_revision: str | None = "0006_livekit_handoff_context"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("handoffs", sa.Column("customer_left_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("handoffs", sa.Column("resolution_reason", sa.String(length=32), nullable=True))
    op.add_column("handoffs", sa.Column("resolution_note", sa.Text(), nullable=True))
    # The seat rule asks "does this operator already hold an open call?" on every accept.
    op.create_index("ix_handoffs_operator_status", "handoffs", ["operator_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_handoffs_operator_status", table_name="handoffs")
    op.drop_column("handoffs", "resolution_note")
    op.drop_column("handoffs", "resolution_reason")
    op.drop_column("handoffs", "customer_left_at")
