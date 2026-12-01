"""The one registry of activity-log actions (logging requirements section 3).
The UI loads it from GET /api/activity/actions for its labels and filters,
so the two can't drift. Add an entry here before recording a new action."""

from typing import TypedDict


class ActionInfo(TypedDict):
    label: str
    level: str  # default level: 'info' | 'warn' | 'error'
    category: str


ACTIONS: dict[str, ActionInfo] = {
    # One action for the whole import pipeline, with stage/outcome in data
    # (logging/ingest-pipelines.md). Level comes from the outcome.
    "ingest": {"label": "Import", "level": "info", "category": "library"},
    "photo_updated": {"label": "Photo details changed", "level": "info", "category": "photo"},
    "photo_tagged": {"label": "Tag added", "level": "info", "category": "photo"},
    "photo_untagged": {"label": "Tag removed", "level": "info", "category": "photo"},
    "photo_person_added": {"label": "Person tagged", "level": "info", "category": "photo"},
    "photo_person_removed": {"label": "Person untagged", "level": "info", "category": "photo"},
    "photo_edited": {"label": "Photo edited", "level": "info", "category": "photo"},
    "metadata_written": {
        "label": "Details written to converted copies",
        "level": "info",
        "category": "photo",
    },
    "album_created": {"label": "Album created", "level": "info", "category": "album"},
    "album_updated": {"label": "Album changed", "level": "info", "category": "album"},
    "album_deleted": {"label": "Album deleted", "level": "info", "category": "album"},
    "album_photos_added": {"label": "Photos added to album", "level": "info", "category": "album"},
    "album_photos_removed": {
        "label": "Photos removed from album",
        "level": "info",
        "category": "album",
    },
    "album_plex_enabled": {"label": "Plex album turned on", "level": "info", "category": "album"},
    "album_plex_disabled": {
        "label": "Plex album turned off",
        "level": "info",
        "category": "album",
    },
    "album_exported": {"label": "Plex album files updated", "level": "info", "category": "album"},
    "album_moved": {"label": "Album moved", "level": "info", "category": "album"},
    "albums_combined": {"label": "Albums combined", "level": "info", "category": "album"},
    "album_flattened": {"label": "Album flattened", "level": "info", "category": "album"},
    "album_removals_restored": {
        "label": "Removed photos restored",
        "level": "info",
        "category": "album",
    },
    "folder_rule_created": {
        "label": "Folder albums turned on",
        "level": "info",
        "category": "album",
    },
    "folder_rule_updated": {"label": "Folder albums changed", "level": "info", "category": "album"},
    "folder_rule_deleted": {
        "label": "Folder albums turned off",
        "level": "info",
        "category": "album",
    },
    "folder_albums_synced": {"label": "Folder albums synced", "level": "info", "category": "album"},
    "person_created": {"label": "Person added", "level": "info", "category": "person"},
    "person_updated": {"label": "Person changed", "level": "info", "category": "person"},
    "person_merged": {"label": "People merged", "level": "info", "category": "person"},
    "settings_changed": {"label": "Settings changed", "level": "info", "category": "settings"},
    "plex_refresh": {"label": "Plex library refresh", "level": "info", "category": "plex"},
    "derivatives_purged": {
        "label": "Unused files deleted",
        "level": "info",
        "category": "storage",
    },
    "thumbnails_regenerated": {
        "label": "Thumbnails regenerated",
        "level": "info",
        "category": "storage",
    },
    "activity_pruned": {"label": "Old activity deleted", "level": "info", "category": "system"},
    "job_failed": {"label": "Job failed", "level": "error", "category": "system"},
}

LEVELS = ("info", "warn", "error")
INGEST_STAGES = (
    "detect",
    "stabilize",
    "identify",
    "match",
    "plan",
    "convert",
    "place",
    "verify",
    "followup",
    "summary",
)
INGEST_OUTCOMES = ("ok", "skipped", "partial", "failed", "planned", "recovered")
