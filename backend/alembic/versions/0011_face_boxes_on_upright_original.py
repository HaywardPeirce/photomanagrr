"""face boxes on the upright original; versions record unapplied orientation

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-30 23:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.services import photo_frames

# revision identifiers, used by Alembic.
revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VERSION_KINDS = ("viewable_conversion", "edit_render")


def _current_steps(bind, photo_id: int) -> list | None:
    """Steps from the upright original to the photo's current version, as
    face_regions.version_steps works them out, from raw rows."""
    row = bind.execute(
        sa.text(
            "SELECT id, parent_derivative_id, ops_json, unapplied_orientation FROM derivatives "
            "WHERE photo_id = :photo AND is_current_viewable = 1"
        ),
        {"photo": photo_id},
    ).first()
    chain = []
    while row is not None:
        chain.append(row)
        row = (
            bind.execute(
                sa.text(
                    "SELECT id, parent_derivative_id, ops_json, unapplied_orientation "
                    "FROM derivatives WHERE id = :id"
                ),
                {"id": row.parent_derivative_id},
            ).first()
            if row.parent_derivative_id
            else None
        )
    if not chain:
        return []
    steps = photo_frames.root_steps(chain[-1].unapplied_orientation)
    for node in reversed(chain):
        ops = photo_frames.op_steps(node.ops_json)
        if ops is None:
            return None
        steps.extend(ops)
    return steps


def _boxes(bind):
    return bind.execute(
        sa.text(
            "SELECT photo_id, person_id, region_x, region_y, region_w, region_h "
            "FROM photo_people WHERE region_x IS NOT NULL"
        )
    ).all()


def _save_box(bind, row, box) -> None:
    bind.execute(
        sa.text(
            "UPDATE photo_people SET region_x = :x, region_y = :y, region_w = :w, region_h = :h "
            "WHERE photo_id = :photo AND person_id = :person"
        ),
        {
            "x": box[0],
            "y": box[1],
            "w": box[2],
            "h": box[3],
            "photo": row.photo_id,
            "person": row.person_id,
        },
    )


def upgrade() -> None:
    with op.batch_alter_table("derivatives") as batch_op:
        batch_op.add_column(
            sa.Column("unapplied_orientation", sa.Integer(), nullable=False, server_default="1")
        )
    bind = op.get_bind()

    # Until now decoding ignored EXIF orientation (except for RAW, where
    # LibRaw applies it), so versions decoded from the original kept the
    # stored pixels.
    roots = bind.execute(
        sa.text(
            "SELECT d.id, p.format, p.exif_json FROM derivatives d "
            "JOIN photos p ON p.id = d.photo_id "
            "WHERE d.parent_derivative_id IS NULL AND d.kind IN :kinds"
        ).bindparams(sa.bindparam("kinds", expanding=True)),
        {"kinds": list(_VERSION_KINDS)},
    ).all()
    for root in roots:
        if (root.format or "").upper() in photo_frames.RAW_FORMATS:
            continue
        orientation = photo_frames.orientation_from_exif(root.exif_json)
        if orientation != 1:
            bind.execute(
                sa.text("UPDATE derivatives SET unapplied_orientation = :o WHERE id = :id"),
                {"o": orientation, "id": root.id},
            )

    # Boxes were drawn on the then-current version -- the current one is the
    # best guess -- and are now stored on the upright original.
    for row in _boxes(bind):
        steps = _current_steps(bind, row.photo_id)
        if steps:
            box = (row.region_x, row.region_y, row.region_w, row.region_h)
            _save_box(bind, row, photo_frames.from_version(box, steps))


def downgrade() -> None:
    bind = op.get_bind()
    for row in _boxes(bind):
        steps = _current_steps(bind, row.photo_id)
        if steps:
            box = (row.region_x, row.region_y, row.region_w, row.region_h)
            on_current = photo_frames.to_version(box, steps)
            if on_current is not None:
                _save_box(bind, row, on_current)
    with op.batch_alter_table("derivatives") as batch_op:
        batch_op.drop_column("unapplied_orientation")
