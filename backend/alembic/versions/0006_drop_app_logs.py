"""drop app_logs table

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Recent logs now come from an in-memory buffer (GET /api/system/logs);
# the DB-backed warning/error log was a stopgap.
def upgrade() -> None:
    with op.batch_alter_table("app_logs", schema=None) as batch_op:
        batch_op.drop_index("ix_app_logs_level_created")
    op.drop_table("app_logs")


def downgrade() -> None:
    op.create_table(
        "app_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("level", sa.String(), nullable=False),
        sa.Column("logger", sa.String(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("app_logs", schema=None) as batch_op:
        batch_op.create_index("ix_app_logs_level_created", ["level", "created_at"], unique=False)
