"""person profile picture, face box timestamps

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-30 21:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A person's profile picture is their face box on this photo; null means
    # "the first face box drawn for them" (see people_service.profile_face).
    with op.batch_alter_table("people") as batch_op:
        batch_op.add_column(sa.Column("profile_photo_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_people_profile_photo", "photos", ["profile_photo_id"], ["id"], ondelete="SET NULL"
        )
    with op.batch_alter_table("photo_people") as batch_op:
        batch_op.add_column(sa.Column("region_set_at", sa.DateTime(), nullable=True))
    # When existing boxes were drawn isn't known; they tie, and photo id breaks
    # the tie.
    op.execute(
        "UPDATE photo_people SET region_set_at = CURRENT_TIMESTAMP WHERE region_x IS NOT NULL"
    )


def downgrade() -> None:
    with op.batch_alter_table("photo_people") as batch_op:
        batch_op.drop_column("region_set_at")
    with op.batch_alter_table("people") as batch_op:
        batch_op.drop_constraint("fk_people_profile_photo", type_="foreignkey")
        batch_op.drop_column("profile_photo_id")
