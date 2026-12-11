"""Persist bot evaluation and order activity for the fleet UI."""

from alembic import op
import sqlalchemy as sa

revision = "h3_bot_activity"
down_revision = "h2_bot_processed_bars"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create per-bot activity history."""
    op.create_table(
        "trading_bot_activity",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "bot_id",
            sa.String(length=36),
            sa.ForeignKey("trading_bots.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_trading_bot_activity_bot_created",
        "trading_bot_activity",
        ["bot_id", "created_at"],
    )


def downgrade() -> None:
    """Drop bot activity history."""
    op.drop_index("ix_trading_bot_activity_bot_created", table_name="trading_bot_activity")
    op.drop_table("trading_bot_activity")
