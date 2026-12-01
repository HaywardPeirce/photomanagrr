from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AlbumFolderSource(BaseModel):
    library_root_id: int
    library_root_label: str
    folder_path: str
    include_subfolders: bool


class AlbumAncestor(BaseModel):
    id: int
    name: str


class AlbumOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    parent_id: int | None
    mode: str
    export_slug: str | None
    cover_photo_id: int | None
    created_at: datetime
    updated_at: datetime
    photo_count: int = 0
    # Distinct photos in this album and every album inside it.
    total_photo_count: int = 0
    child_count: int = 0
    cover_thumbnail_derivative_id: int | None = None
    # Top level first, ending with the parent.
    ancestors: list[AlbumAncestor] = []
    # Folders this album's photos come from; empty for a hand-made album.
    folder_sources: list[AlbumFolderSource] = []
    # Photos removed by hand that its folders still contain.
    excluded_count: int = 0


class AlbumCreateRequest(BaseModel):
    name: str
    mode: str = "tool_only"
    parent_id: int | None = None


class AlbumUpdateRequest(BaseModel):
    name: str | None = None
    cover_photo_id: int | None = None


class AlbumModeRequest(BaseModel):
    mode: str


class AlbumMoveRequest(BaseModel):
    # None moves it to the top level.
    parent_id: int | None


class AlbumCombineRequest(BaseModel):
    # The album this one is merged into.
    target_id: int
    # Renames the combined album too, when given.
    name: str | None = None


class BulkAlbumPhotosRequest(BaseModel):
    photo_ids: list[int]
    remove: bool = False


class FolderAlbumRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    library_root_id: int
    library_root_label: str = ""
    folder_path: str
    plex_visible: bool
    last_synced_at: datetime | None
    created_at: datetime
    album_count: int = 0
    # Folders whose album was deleted, so they're left out.
    left_out_count: int = 0


class FolderAlbumRuleCreate(BaseModel):
    library_root_id: int
    folder_path: str = ""
    plex_visible: bool = False


class FolderAlbumRuleUpdate(BaseModel):
    plex_visible: bool | None = None
    # Another folder in the same library root.
    folder_path: str | None = None


class FolderListing(BaseModel):
    path: str
    folders: list[str]
