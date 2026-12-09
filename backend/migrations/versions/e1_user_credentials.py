"""Add encrypted credentials scoped to authenticated users.

Revision ID: e1_user_credentials
Revises: d2_portfolio_research_jobs
"""

from alembic import op
import sqlalchemy as sa

revision = "e1_user_credentials"
down_revision = "d2_portfolio_research_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the user-owned encrypted credential store."""
    if sa.inspect(op.get_bind()).has_table("user_credentials"):
        return
    op.create_table(
        "user_credentials",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "name", name="uq_user_credentials_user_name"),
    )
    op.create_index("ix_user_credentials_user_id", "user_credentials", ["user_id"])


def downgrade() -> None:
    """Remove the credential store only after its secrets have been cleared.

    Raises:
        RuntimeError: If credentials remain and would be destroyed.
    """
    if not sa.inspect(op.get_bind()).has_table("user_credentials"):
        return
    if op.get_bind().execute(sa.text("SELECT 1 FROM user_credentials LIMIT 1")).first():
        raise RuntimeError("Clear user credentials before downgrading")
    op.drop_index("ix_user_credentials_user_id", table_name="user_credentials")
    op.drop_table("user_credentials")
