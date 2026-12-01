# Implementation notes

## Import pipeline stages

Mapping of photomanagrr's import onto the standard stage names in
ai-project-standards `logging/ingest-pipelines.md`. Every stage is written
through `record_ingest()` (`backend/app/services/activity.py`) as the
`ingest` activity action, with `stage`, `outcome`, `runId` (the job id),
`itemId` (the photo id) and `trigger` (`manual` | `auto`) in its data.

| Stage | Where | When it's recorded |
|---|---|---|
| `detect` | `scan_service.scan_library_root` | Each new or changed file, on manual scans only (scheduled scans report it in the summary; per-file at debug). Also: a tracked file now gone (`reconcile: missing`) or now excluded by the file filter (`reconcile: ignored`), and files that can't be read (`failed`). |
| `stabilize` | — | Skipped. Library folders are read-only archives that files are copied into, not a sync inbox; a half-copied file is picked up as changed on the next scan. |
| `identify` | `scan_service` | Only when the date taken is missing from the metadata (falls back to the file's modified time). |
| `match` | `scan_service` | Every new or changed file: new photo, content changed at the same path, or same content as another photo (sha256), with the existing photo's id. Duplicates are still imported, since the path differs. |
| `plan` | `handlers._handle_import_convert` | One entry per import run, listing each photo's conversions (viewable + thumbnail + preview) and that the original is kept. |
| `convert` | `conversion_service.convert_to_viewable` | Every conversion: input format/size → output format/size, tool, parameters, duration; the error hint on failure. Shared by imports and manual Convert. |
| `place` | `conversion_service.convert_to_viewable` | Every saved derivative: path in the derivatives directory, bytes. Sets the photo to `ready`. |
| `verify` | `conversion_service.convert_to_viewable` | Failures only: the thumbnail or preview wasn't written. |
| `followup` | `handlers` | Once per run: originals are always kept (library mounts are read-only). |
| `summary` | `scan_service`, `handlers` | One per run that did something (always for manual scans), with counts and duration. A run with failures is `partial`, and so is its job. |

Retries: a failure identical to the photo's previous failure at that stage
only bumps `attempts` on the existing entry; the first success after
failures is recorded as `recovered`. Failed photos (`processing_status =
failed`) are listed at `GET /api/system/needs-attention` and on the Jobs
page.

## Scheduled tasks

Defined in `backend/app/services/scheduler.py`; each queues ordinary jobs
with `trigger='auto'` and records last run/status/error/duration in
`scheduled_tasks`.

| Task | When | What |
|---|---|---|
| `nightly_rescan` | 03:00, off by default | Scans every enabled library root. |
| `activity_cleanup` | 03:30 | Deletes activity older than `activity_retention_days` (default 90), then VACUUMs. |

There's deliberately no Plex health check (logging requirements section 4
asks for one per external dependency): Plex is optional here and an
outage only delays Plex album refreshes, which Plex's own periodic scan
covers. Revisit if Plex becomes more than a viewer.

## Album tree and folder albums

Albums form one tree (`albums.parent_id`); the Plex export mirrors it as
nested folders under `plex-export/albums/`. An album's folder name
(`export_slug`) is unique among its siblings and is set while the album or
anything below it is a Plex album (a non-Plex parent still needs a folder to
hold its Plex children). Moves, combines and flattens queue an
`album_export` job with op `rebuild`, which rewrites each link from its
stored path and then removes empty folders. Combine takes an optional
`name` that renames the kept album before the rebuild is queued, so the
rebuild links into the renamed folder.

Folder albums (`app/services/folder_album_service.py`):

- A `folder_album_rules` row says "make albums from this folder and
  everything below it". Rules can't overlap. Every scan of a root with rules
  queues a `folder_album_sync` job after its conversions.
- `album_folders` maps each source folder to one album. Syncs follow the
  mapping, not the folder tree, so reorganizing sticks: combine moves the
  mappings to the target, flatten sets `include_subfolders` (new subfolders
  join that album), and deleting an album leaves its mapping with no album
  (the folder is left out; Settings → Folder albums can undo it).
- A new folder goes under the album of its nearest mapped parent folder.
- A folder album holds the photos directly in its mapped folders. Photos
  added by a sync are `album_photos.source = 'folder'` and are removed when
  they leave the folder; hand-added photos are `'manual'` and never removed.
  Hand removals go in `album_photo_exclusions` so syncs don't re-add them.
- Moved files: the scan matches a new path to a vanished or missing photo by
  sha256 when exactly one old and one new file share the content (otherwise
  both are kept as separate photos and the ambiguity is logged), and records
  `photos.previous_relative_path`. The sync uses that to follow a renamed or
  moved folder: its mapping (and those below it) point at the new path, and
  an album still named after the old folder takes the new name.
- Deleting a rule keeps its albums as ordinary albums (folder-added photos
  become hand-added).
