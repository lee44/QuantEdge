"""Persist AI strategy reviews for simulation variations."""

from alembic import op
import sqlalchemy as sa

revision = "g1_simulation_reviews"
down_revision = "f1_user_trading_environment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "simulation_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("simulation_id", sa.String(36), sa.ForeignKey("simulation_experiments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("variation_key", sa.String(120), nullable=False),
        sa.Column("review_markdown", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "simulation_id", "variation_key", name="uq_simulation_reviews_variation"),
    )
    op.create_index("ix_simulation_reviews_user_id", "simulation_reviews", ["user_id"])
    op.create_index("ix_simulation_reviews_simulation_id", "simulation_reviews", ["simulation_id"])


def downgrade() -> None:
    op.drop_index("ix_simulation_reviews_simulation_id", table_name="simulation_reviews")
    op.drop_index("ix_simulation_reviews_user_id", table_name="simulation_reviews")
    op.drop_table("simulation_reviews")
