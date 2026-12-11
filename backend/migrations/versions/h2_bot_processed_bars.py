"""Track the last completed daily bar evaluated by each trading bot."""

from alembic import op
import sqlalchemy as sa

revision = "h2_bot_processed_bars"
down_revision = "h1_trading_bot_leases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add the persisted last-processed bar timestamp."""
    op.add_column("trading_bots", sa.Column("last_processed_bar_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Remove persisted processed-bar state."""
    op.drop_column("trading_bots", "last_processed_bar_at")
