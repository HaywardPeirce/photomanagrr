from pydantic import BaseModel, ConfigDict


class PersonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    notes: str | None
    # Null when they have no face box anywhere (see people_service).
    profile_picture_url: str | None = None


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


class PeopleGraphLinkOut(BaseModel):
    """Two people who appear in the same photos, and how many."""

    source: int
    target: int
    photo_count: int


class PeopleGraphPersonOut(PersonOut):
    photo_count: int


class PeopleGraphOut(BaseModel):
    people: list[PeopleGraphPersonOut]
    links: list[PeopleGraphLinkOut]


class PersonFaceOut(BaseModel):
    """One of the person's face boxes, as a choice of profile picture."""

    photo_id: int
    image_url: str


class PersonDetailOut(PersonOut):
    photo_count: int
    albums: list[PersonAlbumOut]
    # The photo they picked for their profile picture; null means the first
    # face box drawn for them is used.
    profile_photo_id: int | None
    faces: list[PersonFaceOut]
