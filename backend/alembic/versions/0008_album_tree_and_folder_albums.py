"""album tree, folder albums, photo move tracking

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-29 23:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The initial schema's unique constraint on export_slug has no name; this
# convention gives the reflected one a name so it can be dropped.
_NAMING = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def upgrade() -> None:
    # Folder names only need to be unique among siblings now (checked in code).
    with op.batch_alter_table("albums", naming_convention=_NAMING) as batch_op:
        batch_op.drop_constraint("uq_albums_export_slug", type_="unique")
        batch_op.add_column(sa.Column("parent_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_albums_parent", "albums", ["parent_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.create_index("ix_albums_parent", ["parent_id"])

    with op.batch_alter_table("album_photos") as batch_op:
        batch_op.add_column(
            sa.Column("source", sa.String(), nullable=False, server_default="manual")
        )
    with op.batch_alter_table("photos") as batch_op:
        batch_op.add_column(sa.Column("previous_relative_path", sa.String(), nullable=True))

    op.create_table(
        "album_photo_exclusions",
        sa.Column("album_id", sa.Integer(), nullable=False),
        sa.Column("photo_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["album_id"], ["albums.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["photo_id"], ["photos.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("album_id", "photo_id"),
    )
    op.create_table(
        "folder_album_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("library_root_id", sa.Integer(), nullable=False),
        sa.Column("folder_path", sa.String(), nullable=False),
        sa.Column("plex_visible", sa.Boolean(), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["library_root_id"], ["library_roots.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "album_folders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("rule_id", sa.Integer(), nullable=False),
        sa.Column("library_root_id", sa.Integer(), nullable=False),
        sa.Column("folder_path", sa.String(), nullable=False),
        sa.Column("album_id", sa.Integer(), nullable=True),
        sa.Column("include_subfolders", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["rule_id"], ["folder_album_rules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["library_root_id"], ["library_roots.id"]),
        sa.ForeignKeyConstraint(["album_id"], ["albums.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("library_root_id", "folder_path", name="ix_album_folders_root_path"),
    )
    with op.batch_alter_table("album_folders") as batch_op:
        batch_op.create_index("ix_album_folders_album", ["album_id"])


def downgrade() -> None:
    op.drop_table("album_folders")
    op.drop_table("folder_album_rules")
    op.drop_table("album_photo_exclusions")
    with op.batch_alter_table("photos") as batch_op:
        batch_op.drop_column("previous_relative_path")
    with op.batch_alter_table("album_photos") as batch_op:
        batch_op.drop_column("source")
    with op.batch_alter_table("albums") as batch_op:
        batch_op.drop_index("ix_albums_parent")
        batch_op.drop_constraint("fk_albums_parent", type_="foreignkey")
        batch_op.drop_column("parent_id")
        batch_op.create_unique_constraint("uq_albums_export_slug", ["export_slug"])
