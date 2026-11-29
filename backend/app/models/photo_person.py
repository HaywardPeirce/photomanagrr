from sqlalchemy import Float, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PhotoPerson(Base):
    """Association between a Photo and a Person, extended (beyond a plain
    many-to-many) to optionally carry where in the photo that person is --
    mirrors AlbumPhoto (app/models/album.py) rather than the simpler
    Table-based photo_tags, since a region needs its own columns. Neither
    Photo nor Person exposes a convenience relationship for this; all access
    goes through PhotoPerson directly, same as AlbumPhoto."""

    __tablename__ = "photo_people"

    photo_id: Mapped[int] = mapped_column(
        ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True
    )
    person_id: Mapped[int] = mapped_column(
        ForeignKey("people.id", ondelete="CASCADE"), primary_key=True
    )
    # Normalized 0..1 photo-space, same convention as the crop edit op
    # (image_service._apply_crop). All four null == tagged, no box drawn yet;
    # all four set == box drawn. Enforced all-or-nothing at the API layer,
    # not a DB constraint.
    region_x: Mapped[float | None] = mapped_column(Float, nullable=True)
    region_y: Mapped[float | None] = mapped_column(Float, nullable=True)
    region_w: Mapped[float | None] = mapped_column(Float, nullable=True)
    region_h: Mapped[float | None] = mapped_column(Float, nullable=True)

    __table_args__ = (Index("ix_photo_people_person", "person_id"),)
