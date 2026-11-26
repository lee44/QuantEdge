"""persist external broker order identifiers"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "8f3_paper_broker_order_id"
down_revision = "7f2_phase2"
branch_labels = None
depends_on = None

def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("orders")}
    if "broker_order_id" not in columns:
        # Adding the nullable column in place avoids recreating ``orders``.
        # Recreate mode attempts to drop orders_pkey, which PostgreSQL rejects
        # while the ledger tables still reference orders.id.
        op.add_column("orders", sa.Column("broker_order_id", sa.String(128), nullable=True))

    # A unique index provides the same nullable uniqueness semantics as a
    # unique constraint and is supported by both PostgreSQL and SQLite.
    indexes = {index["name"] for index in inspect(bind).get_indexes("orders")}
    if "uq_orders_broker_order_id" not in indexes:
        op.create_index(
            "uq_orders_broker_order_id",
            "orders",
            ["broker_order_id"],
            unique=True,
        )

def downgrade() -> None:
    op.drop_index("uq_orders_broker_order_id", table_name="orders")
    op.drop_column("orders", "broker_order_id")
