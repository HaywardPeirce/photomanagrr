"""add photo processing state columns

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-29 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("photos", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("processing_status", sa.String(), nullable=False, server_default="ready")
        )
        batch_op.add_column(sa.Column("processing_stage", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("processing_error", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("processing_updated_at", sa.DateTime(), nullable=True))
        batch_op.create_index("ix_photos_processing_status", ["processing_status"])

    # Existing photos that were never converted have nothing that will pick
    # them up again, so they start out as failed (with a retry hint) rather
    # than as a spinner that never resolves.
    op.execute(
        """
        UPDATE photos
        SET processing_status = 'failed',
            processing_stage = 'convert',
            processing_error = 'Not converted yet. Open the photo and use Convert.'
        WHERE NOT EXISTS (
            SELECT 1 FROM derivatives
            WHERE derivatives.photo_id = photos.id AND derivatives.is_current_viewable
        )
        """
    )


def downgrade() -> None:
    with op.batch_alter_table("photos", schema=None) as batch_op:
        batch_op.drop_index("ix_photos_processing_status")
        batch_op.drop_column("processing_updated_at")
        batch_op.drop_column("processing_error")
        batch_op.drop_column("processing_stage")
        batch_op.drop_column("processing_status")
