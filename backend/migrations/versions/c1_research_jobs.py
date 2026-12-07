"""Persist user-scoped TradingAgents research jobs."""

from alembic import op
import sqlalchemy as sa

revision = "c1_research_jobs"
down_revision = "b3_simulation_names"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create research job records and their user lookup indexes."""
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("research_jobs"):
        op.create_table(
            "research_jobs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("symbol", sa.String(20), nullable=False),
            sa.Column("analysis_date", sa.String(10), nullable=False),
            sa.Column("provider", sa.String(20), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("report_json", sa.Text(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("research_jobs")}
    if "ix_research_jobs_user_id" not in indexes:
        op.create_index("ix_research_jobs_user_id", "research_jobs", ["user_id"])
    if "ix_research_jobs_user_created" not in indexes:
        op.create_index("ix_research_jobs_user_created", "research_jobs", ["user_id", "created_at"])
    if "ix_research_jobs_active_unique" not in indexes:
        condition = sa.text("status IN ('QUEUED', 'RUNNING')")
        op.create_index("ix_research_jobs_active_unique", "research_jobs",
                        ["user_id", "symbol", "analysis_date", "provider"], unique=True,
                        sqlite_where=condition, postgresql_where=condition)


def downgrade() -> None:
    """Remove research job records."""
    op.drop_index("ix_research_jobs_active_unique", table_name="research_jobs")
    op.drop_index("ix_research_jobs_user_created", table_name="research_jobs")
    op.drop_index("ix_research_jobs_user_id", table_name="research_jobs")
    op.drop_table("research_jobs")
