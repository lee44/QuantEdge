"""Persist notification read state per user."""

from alembic import op
import sqlalchemy as sa

revision = "i1_notification_reads"
down_revision = "h3_bot_activity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create notification read markers."""
    op.create_table(
        "notification_reads",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("audit_id", sa.String(length=36), sa.ForeignKey("audit_logs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "audit_id"),
    )
    op.create_index("ix_notification_reads_user_id", "notification_reads", ["user_id"])
    op.create_index("ix_notification_reads_audit_id", "notification_reads", ["audit_id"])


def downgrade() -> None:
    """Remove notification read markers."""
    op.drop_index("ix_notification_reads_audit_id", table_name="notification_reads")
    op.drop_index("ix_notification_reads_user_id", table_name="notification_reads")
    op.drop_table("notification_reads")
