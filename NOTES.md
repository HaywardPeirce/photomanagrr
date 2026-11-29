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
