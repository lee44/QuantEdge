"""Persist each user's selected mode and bind external brokerage accounts.

Revision ID: f1_user_trading_environment
Revises: e1_user_credentials
"""

from alembic import op
import sqlalchemy as sa

revision = "f1_user_trading_environment"
down_revision = "e1_user_credentials"
branch_labels = None
depends_on = None

_BROKER_ACCOUNT_INDEX = "uq_brokerage_accounts_environment_broker_account_id"


def upgrade() -> None:
    """Add safe simulation defaults and unique external account binding."""
    bind = op.get_bind()
    user_columns = {column["name"] for column in sa.inspect(bind).get_columns("users")}
    if "selected_environment" not in user_columns:
        op.add_column(
            "users",
            sa.Column(
                "selected_environment",
                sa.String(20),
                nullable=False,
                server_default="SIMULATION",
            ),
        )

    account_columns = {column["name"] for column in sa.inspect(bind).get_columns("brokerage_accounts")}
    if "broker_account_id" not in account_columns:
        op.add_column(
            "brokerage_accounts",
            sa.Column("broker_account_id", sa.String(128), nullable=True),
        )

    account_indexes = {index["name"] for index in sa.inspect(bind).get_indexes("brokerage_accounts")}
    if _BROKER_ACCOUNT_INDEX not in account_indexes:
        condition = sa.text("broker_account_id IS NOT NULL")
        op.create_index(
            _BROKER_ACCOUNT_INDEX,
            "brokerage_accounts",
            ["environment", "broker_account_id"],
            unique=True,
            sqlite_where=condition,
            postgresql_where=condition,
        )


def downgrade() -> None:
    """Remove the mode schema only while it contains no selected or bound accounts.

    Raises:
        RuntimeError: If rollback would discard a mode choice or broker binding.
    """
    bind = op.get_bind()
    selected = bind.execute(
        sa.text("SELECT 1 FROM users WHERE selected_environment != 'SIMULATION' LIMIT 1")
    ).first()
    bound = bind.execute(
        sa.text("SELECT 1 FROM brokerage_accounts WHERE broker_account_id IS NOT NULL LIMIT 1")
    ).first()
    if selected or bound:
        raise RuntimeError("Select simulation and clear external account bindings before downgrading")
    op.drop_index(_BROKER_ACCOUNT_INDEX, table_name="brokerage_accounts")
    op.drop_column("brokerage_accounts", "broker_account_id")
    op.drop_column("users", "selected_environment")
