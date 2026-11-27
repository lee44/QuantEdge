"""add simulation names"""
from alembic import op
import sqlalchemy as sa

revision = "b3_simulation_names"
down_revision = "b2_simulation_experiments"
branch_labels = None
depends_on = None

def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "name" not in {column["name"] for column in inspector.get_columns("simulation_experiments")}:
        op.add_column("simulation_experiments", sa.Column("name", sa.String(120), nullable=True))
    op.execute("UPDATE simulation_experiments SET name = 'Untitled simulation' WHERE name IS NULL")
    with op.batch_alter_table("simulation_experiments") as batch_op:
        batch_op.alter_column("name", existing_type=sa.String(120), nullable=False, server_default="Untitled simulation")

def downgrade() -> None:
    op.drop_column("simulation_experiments", "name")
