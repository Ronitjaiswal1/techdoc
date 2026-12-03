"""initial schema: tasks, attempts, stages, assets

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "tasks",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("current_stage", sa.String(32)),
        sa.Column("filename", sa.String(160)), sa.Column("content_type", sa.String(32)),
        sa.Column("image_sha256", sa.String(64), nullable=False), sa.Column("image_path", sa.String(255), nullable=False),
        sa.Column("width", sa.Integer), sa.Column("height", sa.Integer), sa.Column("size_bytes", sa.Integer),
        sa.Column("provider", sa.String(32)), sa.Column("live", sa.Boolean),
        sa.Column("error_category", sa.String(48)), sa.Column("error_message", sa.Text),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("cancel_requested", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("lease_owner", sa.String(96)), sa.Column("lease_expires", sa.Float),
        sa.Column("result_status", sa.String(16)), sa.Column("model_versions", sa.Text),
        sa.Column("created_at", sa.String(32), nullable=False), sa.Column("updated_at", sa.String(32), nullable=False),
        sa.Column("finished_at", sa.String(32)),
    )
    op.create_index("ix_tasks_status_created", "tasks", ["status", "created_at"])
    op.create_table(
        "attempts",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("task_id", sa.String(32), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("n", sa.Integer, nullable=False), sa.Column("worker", sa.String(96), nullable=False),
        sa.Column("provider", sa.String(32)), sa.Column("outcome", sa.String(24)),
        sa.Column("error_category", sa.String(48)), sa.Column("error_message", sa.Text),
        sa.Column("started_at", sa.String(32), nullable=False), sa.Column("finished_at", sa.String(32)),
    )
    op.create_index("ix_attempts_task_id", "attempts", ["task_id"])
    op.create_table(
        "stages",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("task_id", sa.String(32), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt", sa.Integer, nullable=False), sa.Column("name", sa.String(32), nullable=False),
        sa.Column("state", sa.String(16), nullable=False), sa.Column("info", sa.Text),
        sa.Column("started_at", sa.String(32), nullable=False), sa.Column("finished_at", sa.String(32)),
        sa.Column("seconds", sa.Float),
    )
    op.create_index("ix_stages_task_id", "stages", ["task_id"])
    op.create_table(
        "assets",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("task_id", sa.String(32), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rel_path", sa.String(255), nullable=False), sa.Column("kind", sa.String(24)),
    )
    op.create_index("ix_assets_task_id", "assets", ["task_id"])


def downgrade():
    for t in ("assets", "stages", "attempts", "tasks"):
        op.drop_table(t)
