"""persist simulation experiment results"""
from alembic import op
import sqlalchemy as sa

revision = "b2_simulation_experiments"
down_revision = "a1_trading_bots"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "simulation_experiments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("strategy_id", sa.String(40), nullable=False),
        sa.Column("symbols_json", sa.Text(), nullable=False),
        sa.Column("parameters_json", sa.Text(), nullable=False),
        sa.Column("results_json", sa.Text(), nullable=False),
        sa.Column("dataset_path", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_simulation_experiments_user_id", "simulation_experiments", ["user_id"])
    op.create_index("ix_simulation_experiments_created_at", "simulation_experiments", ["created_at"])

def downgrade() -> None:
    op.drop_index("ix_simulation_experiments_created_at", table_name="simulation_experiments")
    op.drop_index("ix_simulation_experiments_user_id", table_name="simulation_experiments")
    op.drop_table("simulation_experiments")
