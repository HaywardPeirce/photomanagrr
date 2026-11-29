"""activity log, scheduled tasks, job trigger, fast-scan mtime

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-29 22:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "activity",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("level", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.String(), nullable=True),
        sa.Column("entity_id", sa.Integer(), nullable=True),
        sa.Column("data", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("activity", schema=None) as batch_op:
        batch_op.create_index("ix_activity_created", ["created_at"])
        batch_op.create_index("ix_activity_action", ["action"])
        batch_op.create_index("ix_activity_entity", ["entity_type", "entity_id"])

    op.create_table(
        "scheduled_tasks",
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_status", sa.String(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_duration_ms", sa.Float(), nullable=True),
        sa.Column("last_job_ids", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("key"),
    )

    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("trigger", sa.String(), nullable=False, server_default="manual")
        )
    with op.batch_alter_table("app_settings", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("activity_retention_days", sa.Integer(), nullable=False, server_default="90")
        )
        batch_op.add_column(
            sa.Column("nightly_rescan_enabled", sa.Boolean(), nullable=False, server_default="0")
        )
    with op.batch_alter_table("photos", schema=None) as batch_op:
        batch_op.add_column(sa.Column("source_mtime", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("photos", schema=None) as batch_op:
        batch_op.drop_column("source_mtime")
    with op.batch_alter_table("app_settings", schema=None) as batch_op:
        batch_op.drop_column("nightly_rescan_enabled")
        batch_op.drop_column("activity_retention_days")
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.drop_column("trigger")
    op.drop_table("scheduled_tasks")
    with op.batch_alter_table("activity", schema=None) as batch_op:
        batch_op.drop_index("ix_activity_entity")
        batch_op.drop_index("ix_activity_action")
        batch_op.drop_index("ix_activity_created")
    op.drop_table("activity")
