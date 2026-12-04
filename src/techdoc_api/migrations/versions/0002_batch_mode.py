"""operating mode + batch-inference queue: tasks.mode, tasks.batch_state, tasks.batch_key

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("tasks") as b:
        b.add_column(sa.Column("mode", sa.String(8)))           # live | batch | demo (of the result)
        b.add_column(sa.Column("batch_state", sa.String(12)))   # NULL | waiting | ready
        b.add_column(sa.Column("batch_key", sa.String(32)))     # sha256[:32] of the input (outbox name)
        b.create_index("ix_tasks_batch_state", ["batch_state"])


def downgrade():
    with op.batch_alter_table("tasks") as b:
        b.drop_index("ix_tasks_batch_state")
        b.drop_column("batch_key")
        b.drop_column("batch_state")
        b.drop_column("mode")
