"""Store position-aware research separately from Markets reports."""

import json

from alembic import op
import sqlalchemy as sa

revision = "d2_portfolio_research_jobs"
down_revision = "c1_research_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the user-scoped Portfolio research table and indexes."""
    if not sa.inspect(op.get_bind()).has_table("portfolio_research_jobs"):
        op.create_table(
            "portfolio_research_jobs",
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
    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("portfolio_research_jobs")}
    if "ix_portfolio_research_jobs_user_id" not in indexes:
        op.create_index("ix_portfolio_research_jobs_user_id", "portfolio_research_jobs", ["user_id"])
    if "ix_portfolio_research_jobs_user_created" not in indexes:
        op.create_index("ix_portfolio_research_jobs_user_created", "portfolio_research_jobs", ["user_id", "created_at"])
    condition = sa.text("status IN ('QUEUED', 'RUNNING')")
    if "ix_portfolio_research_jobs_active_unique" not in indexes:
        op.create_index("ix_portfolio_research_jobs_active_unique", "portfolio_research_jobs",
                        ["user_id", "symbol", "analysis_date", "provider"], unique=True,
                        sqlite_where=condition, postgresql_where=condition)
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, user_id, symbol, analysis_date, provider, status, report_json, "
                                "error, created_at, updated_at FROM research_jobs WHERE report_json IS NOT NULL")).mappings().all()
    for row in rows:
        try:
            report = json.loads(row["report_json"])
        except (TypeError, ValueError):
            continue
        if not isinstance(report, dict) or not report.get("position_context"):
            continue
        bind.execute(sa.text("INSERT INTO portfolio_research_jobs "
                             "(id, user_id, symbol, analysis_date, provider, status, report_json, error, created_at, updated_at) "
                             "VALUES (:id, :user_id, :symbol, :analysis_date, :provider, :status, :report_json, :error, :created_at, :updated_at)"),
                     dict(row))
        bind.execute(sa.text("DELETE FROM research_jobs WHERE id = :id"), {"id": row["id"]})


def downgrade() -> None:
    """Return completed Portfolio reports before removing their table."""
    bind = op.get_bind()
    active = bind.execute(sa.text("SELECT 1 FROM portfolio_research_jobs "
                                  "WHERE status IN ('QUEUED', 'RUNNING') LIMIT 1")).first()
    if active:
        raise RuntimeError("Finish active Portfolio research before downgrading")
    rows = bind.execute(sa.text("SELECT id, user_id, symbol, analysis_date, provider, status, report_json, "
                                "error, created_at, updated_at FROM portfolio_research_jobs"))
    for row in rows.mappings():
        bind.execute(sa.text("INSERT INTO research_jobs "
                             "(id, user_id, symbol, analysis_date, provider, status, report_json, error, created_at, updated_at) "
                             "VALUES (:id, :user_id, :symbol, :analysis_date, :provider, :status, :report_json, :error, :created_at, :updated_at)"),
                     dict(row))
    op.drop_index("ix_portfolio_research_jobs_active_unique", table_name="portfolio_research_jobs")
    op.drop_index("ix_portfolio_research_jobs_user_created", table_name="portfolio_research_jobs")
    op.drop_index("ix_portfolio_research_jobs_user_id", table_name="portfolio_research_jobs")
    op.drop_table("portfolio_research_jobs")
