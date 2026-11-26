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
    with op.batch_alter_table("orders", recreate="always") as batch_op:
        if "broker_order_id" not in columns:
            batch_op.add_column(sa.Column("broker_order_id", sa.String(128), nullable=True))
        batch_op.create_unique_constraint("uq_orders_broker_order_id", ["broker_order_id"])

def downgrade() -> None:
    op.drop_constraint("uq_orders_broker_order_id", "orders", type_="unique")
    op.drop_column("orders", "broker_order_id")
