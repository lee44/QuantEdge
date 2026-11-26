"""add user-owned watchlists"""
from alembic import op
import sqlalchemy as sa

revision = "9a1_phase2_watchlists"
down_revision = "8f3_paper_broker_order_id"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table("watchlists",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("symbol", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "symbol"))
    op.create_index("ix_watchlists_user_id", "watchlists", ["user_id"])

def downgrade() -> None:
    op.drop_index("ix_watchlists_user_id", table_name="watchlists")
    op.drop_table("watchlists")
