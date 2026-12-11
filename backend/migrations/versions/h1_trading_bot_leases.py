"""Add shared leases for trading bot workers."""

from alembic import op
import sqlalchemy as sa

revision = "h1_trading_bot_leases"
down_revision = ("b4_simulation_jobs", "g1_simulation_reviews")
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add nullable worker lease ownership and expiry fields."""
    op.add_column("trading_bots", sa.Column("lease_owner", sa.String(120), nullable=True))
    op.add_column("trading_bots", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Remove worker lease fields after bot workers are stopped."""
    op.drop_column("trading_bots", "lease_expires_at")
    op.drop_column("trading_bots", "lease_owner")
