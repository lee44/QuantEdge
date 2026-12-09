"""Add simulation job lifecycle fields."""

from alembic import op
import sqlalchemy as sa

revision = "b4_simulation_jobs"
down_revision = ("c1_research_jobs", "f1_user_trading_environment")
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add persisted request, status, progress, and failure fields."""
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("simulation_experiments")}
    additions = (
        ("request_json", sa.Text(), "{}"),
        ("status", sa.String(20), "SUCCEEDED"),
        ("progress", sa.Integer(), "100"),
        ("error", sa.Text(), None),
        ("started_at", sa.DateTime(timezone=True), None),
        ("finished_at", sa.DateTime(timezone=True), None),
    )
    for name, column_type, default in additions:
        if name not in existing:
            column = sa.Column(name, column_type, nullable=True, server_default=default)
            op.add_column("simulation_experiments", column)
    op.execute("UPDATE simulation_experiments SET request_json = '{}' WHERE request_json IS NULL")
    op.execute("UPDATE simulation_experiments SET status = 'SUCCEEDED' WHERE status IS NULL")
    op.execute("UPDATE simulation_experiments SET progress = 100 WHERE progress IS NULL")


def downgrade() -> None:
    """Remove simulation job lifecycle fields."""
    for name in ("finished_at", "started_at", "error", "progress", "status", "request_json"):
        op.drop_column("simulation_experiments", name)
