from pydantic import BaseModel


class PlexSettingsOut(BaseModel):
    plex_base_url: str | None
    plex_section_id: str | None
    plex_auto_refresh: bool
    # The token itself is write-only (never echoed back) -- the UI shows a
    # masked placeholder driven by this flag instead.
    has_token: bool


class PlexSettingsUpdate(BaseModel):
    plex_base_url: str | None = None
    plex_token: str | None = None
    plex_section_id: str | None = None
    plex_auto_refresh: bool | None = None


class PlexTestResult(BaseModel):
    ok: bool
    server_name: str | None = None
    error: str | None = None


class PlexSectionOut(BaseModel):
    key: str | None
    title: str | None
    type: str | None
