"""add persisted simulation trading bots"""
from alembic import op
import sqlalchemy as sa
revision = "a1_trading_bots"
down_revision = "9a1_phase2_watchlists"
branch_labels = None
depends_on = None
def upgrade() -> None:
    op.create_table("trading_bots", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("name", sa.String(80), nullable=False), sa.Column("strategy_id", sa.String(40), nullable=False), sa.Column("symbol", sa.String(10), nullable=False), sa.Column("parameters_json", sa.Text(), nullable=False), sa.Column("environment", sa.String(20), nullable=False), sa.Column("status", sa.String(20), nullable=False), sa.Column("last_state", sa.String(30)), sa.Column("last_error", sa.Text()), sa.Column("last_heartbeat_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_trading_bots_user_id", "trading_bots", ["user_id"])
    op.create_index("ix_trading_bots_user_status", "trading_bots", ["user_id", "status"])
def downgrade() -> None:
    op.drop_index("ix_trading_bots_user_status", table_name="trading_bots"); op.drop_index("ix_trading_bots_user_id", table_name="trading_bots"); op.drop_table("trading_bots")
