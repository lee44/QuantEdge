"""phase 2 persisted execution and risk ledger"""
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op

revision: str = "7f2_phase2"
down_revision: str | None = "022493eddce9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

def upgrade() -> None:
    op.create_table("executions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("order_id", sa.String(36), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False), sa.Column("quantity", sa.Numeric(20, 8), nullable=False), sa.Column("price", sa.Numeric(20, 8), nullable=False), sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False), sa.Column("broker_execution_id", sa.String(128), unique=True))
    op.create_index("ix_executions_order_id", "executions", ["order_id"])
    op.create_table("risk_profiles", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False), sa.Column("max_order_notional", sa.Numeric(20, 8), nullable=False), sa.Column("max_position_percent", sa.Numeric(10, 4), nullable=False), sa.Column("max_order_quantity", sa.Numeric(20, 8), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("risk_events", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("order_id", sa.String(36), sa.ForeignKey("orders.id", ondelete="SET NULL")), sa.Column("approved", sa.Boolean(), nullable=False), sa.Column("reasons", sa.Text()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_risk_events_user_id", "risk_events", ["user_id"])
    op.create_table("portfolio_snapshots", sa.Column("id", sa.String(36), primary_key=True), sa.Column("account_id", sa.String(36), sa.ForeignKey("brokerage_accounts.id", ondelete="CASCADE"), nullable=False), sa.Column("cash", sa.Numeric(20, 8), nullable=False), sa.Column("equity", sa.Numeric(20, 8), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_portfolio_snapshots_account_id", "portfolio_snapshots", ["account_id"])
    op.create_index("ix_portfolio_snapshots_created_at", "portfolio_snapshots", ["created_at"])
    op.create_table("cash_flows", sa.Column("id", sa.String(36), primary_key=True), sa.Column("account_id", sa.String(36), sa.ForeignKey("brokerage_accounts.id", ondelete="CASCADE"), nullable=False), sa.Column("amount", sa.Numeric(20, 8), nullable=False), sa.Column("reason", sa.String(80), nullable=False), sa.Column("order_id", sa.String(36), sa.ForeignKey("orders.id", ondelete="SET NULL")), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_cash_flows_account_id", "cash_flows", ["account_id"])

def downgrade() -> None:
    for table in ("cash_flows", "portfolio_snapshots", "risk_events", "risk_profiles", "executions"):
        op.drop_table(table)
