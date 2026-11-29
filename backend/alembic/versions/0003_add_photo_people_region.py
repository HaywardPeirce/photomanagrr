"""add photo_people region columns

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-16 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("photo_people", schema=None) as batch_op:
        batch_op.add_column(sa.Column("region_x", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("region_y", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("region_w", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("region_h", sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("photo_people", schema=None) as batch_op:
        batch_op.drop_column("region_h")
        batch_op.drop_column("region_w")
        batch_op.drop_column("region_y")
        batch_op.drop_column("region_x")
