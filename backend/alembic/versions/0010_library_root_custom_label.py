"""library root custom label

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-30 22:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A name given in Settings; null means the LIBRARY_ROOT_<KEY>_LABEL one.
    with op.batch_alter_table("library_roots") as batch_op:
        batch_op.add_column(sa.Column("custom_label", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("library_roots") as batch_op:
        batch_op.drop_column("custom_label")
