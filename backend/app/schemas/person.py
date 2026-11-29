from pydantic import BaseModel, ConfigDict


class PersonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    notes: str | None


class PersonInPhotoOut(PersonOut):
    """PersonOut plus this specific photo's tagged-region, if one has been
    drawn -- null when the person is tagged but no box has been placed yet."""

    region_x: float | None = None
    region_y: float | None = None
    region_w: float | None = None
    region_h: float | None = None


class PersonAlbumOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    mode: str


class PersonDetailOut(PersonOut):
    photo_count: int
    albums: list[PersonAlbumOut]
