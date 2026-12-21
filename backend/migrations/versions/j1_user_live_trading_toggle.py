"""Add an explicit per-user live order switch."""

from alembic import op
import sqlalchemy as sa

revision = "j1_user_live_trading_toggle"
down_revision = "i1_notification_reads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add live order permission, disabled for every existing user."""
    op.add_column("users", sa.Column("live_orders_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    """Remove the per-user live order permission."""
    op.drop_column("users", "live_orders_enabled")
