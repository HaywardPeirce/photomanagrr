# photomanagrr

A self-hosted photo/image library manager for a home archive of scanned
slides, negatives, and prints. Built to replace Immich after it crash-looped
and locked up the host — this is deliberately smaller in scope: single
household, VPN-only, no facial recognition, no mobile app, no multi-user
accounts.

There is intentionally **no login** — the app trusts anyone who can reach it
on the network, which is only possible over the VPN in the first place.
Don't expose this container's port to the public internet.

## Principles

- **Original files are never modified or deleted.** Library roots are
  mounted read-only. Every edit, conversion, and thumbnail is a *derivative*
  stored separately.
- **No hidden filesystem magic.** Every derivative file on disk has a
  corresponding row in the database that explains where it came from.
- **SQLite is the single source of truth.** No sidecar files, no
  `.photomanagrr` folders scattered through your library. Back up one file
  (`data/photomanagrr.sqlite`) and you have everything: tags, people,
  albums, edit history.

## Architecture at a glance

- **Backend**: Python 3.12, FastAPI, SQLAlchemy + Alembic, SQLite (WAL
  mode). A single in-process asyncio job queue runs background work
  (scans, conversions, edit renders, album exports) — no Redis/Celery.
  Jobs don't survive a restart; any left `queued`/`running` are marked
  `interrupted` on boot and can be re-triggered from the UI.
- **Frontend**: React 19 + TypeScript, Vite, TanStack Query, Tailwind CSS.
- **Images**: Pillow + `pillow-heif` (JPEG/PNG/HEIC/AVIF), `tifffile` (TIFF,
  including 16-bit — Pillow silently downcasts 16-bit TIFF to 8-bit, so it's
  used only as a fallback), `rawpy` (RAW: DNG/CR2/NEF/ARW), `exiftool` for
  metadata extraction.
- **Deployment**: one combined Docker image (FastAPI serves the built
  frontend too), published to GHCR via GitHub Actions.

## First-run setup

1. Copy the env template and fill in real paths:

   ```bash
   cp .env.example .env
   ```

   - `LIBRARY_ROOT_SLIDES_HOST_PATH` / `..._CONTAINER_PATH` / `..._LABEL`:
     one triple per archive folder you want scanned. The `SLIDES` part of
     the variable name is an arbitrary key — copy the triple and change the
     key (e.g. `LIBRARY_ROOT_PRINTS_...`) to add a second root. Each root
     also needs a matching read-only volume line in `docker-compose.yml`.
   - `FAMILY_MEDIA_HOST_PATH`: a host path already mounted into your Plex
     container (or a subfolder of one). photomanagrr writes its derivatives
     and Plex-visible album exports under
     `$FAMILY_MEDIA_CONTAINER_PATH/photomanagrr/` inside this — see
     "Plex integration" below for why.
   - Plex server URL/token are **not** set here — they're configured at
     runtime from Settings > Plex, so you can change them without
     redeploying.

2. Start the container:

   ```bash
   docker compose up -d
   ```

   Migrations run automatically on first boot.

3. Open `http://<server>:8000` (or whatever `APP_PORT` you set), go to
   **Settings > Library**, and click **Scan now** on each configured root.

### Local development (no Docker)

```bash
make install   # uv sync (backend) + npm install (frontend)
make dev       # uvicorn --reload + vite dev server, concurrently
make check     # ruff + pytest (backend), tsc + oxlint (frontend)
```

A change isn't done until `make check` passes.

`make dev` reads `backend/.env` the same way the container does — the app
loads it into the process environment on startup, so library roots defined
there are picked up without any extra export step.

## How it works

### Scanning

A scan walks a library root's read-only mount, hashes each file (sha256),
and upserts a `photos` row per file. Re-scanning is cheap: a file whose
size and modified time match the last scan is skipped without being read
again, and one with an unchanged hash isn't re-imported. A file that
disappears from disk is flagged `is_missing` rather than deleted from the
database — the row (tags, people,
album membership, edit history) survives even if the original goes away,
and reappears automatically if the file comes back. A previously imported
file that the scan now ignores (e.g. a macOS `._` metadata file) is marked
ignored rather than missing.

Scans run from Settings > Library, or every night at 03:00 if "Rescan the
library every night" is on in Settings > Background tasks (set `TZ` in
`.env` so that's your local 03:00). Each step of an import — found,
metadata read, matched, converted, saved — is recorded in the activity log;
see [NOTES.md](NOTES.md) for how they map to the standard pipeline stages.
Photos that fail are listed under **Needs attention** in Settings > Jobs,
with a plain-language reason and a Retry button.

### Conversion (archival → viewable)

Browsers can't display most RAW/TIFF files, so before a photo shows up
properly in the grid it needs a **viewable conversion**: decode the
original at full precision, correct any embedded ICC color profile to
sRGB, and re-encode as JPEG or AVIF. This runs as a background job (single
or bulk, from the Library view or Settings > Conversion defaults) and
produces a `derivatives` row (`kind=viewable_conversion`), plus a small
thumbnail derivative for the grid. The original file is only ever read,
never touched.

### Editing

Edits (invert, color-cast/channel curves, crop, rotate, exposure/contrast)
are stored as an ordered list of operations, not baked into a single flat
image. Applying an edit re-decodes the *base* derivative at full
resolution/bit-depth, applies the ops, and writes a new derivative whose
`parent_derivative_id` points at the base — so History is a real lineage
graph, and you can branch a new edit from any earlier version, not just the
latest. The live editor preview in the browser is a capped-resolution
canvas approximation of the same ops for responsiveness; the saved result
is always rendered server-side at full precision.

### Albums and Plex

Albums are either **tool-only** (organizational, visible only inside
photomanagrr) or **Plex-visible**. Making an album Plex-visible exports it
as a folder of symlinks under
`$FAMILY_MEDIA_CONTAINER_PATH/photomanagrr/plex-export/albums/<album name>/`,
each symlink pointing at the photo's current viewable derivative in
`.../photomanagrr/derivatives/`. Because both directories live under the
same host path that's already mounted into your Plex container, Plex picks
up the album automatically — **no changes to Plex's own docker-compose.yml
are needed.**

The symlinks are **relative** (computed via `os.path.relpath`), not
absolute — this matters because photomanagrr's container and Plex's
container almost certainly mount that shared host path at different
absolute paths inside their own filesystems. A relative symlink resolves
correctly regardless of what either container calls the parent directory;
an absolute one would silently break.

Plex shows a folder's name as the album name, so the folder is named after
the album (made filesystem-safe, with " (2)" added if two albums would
clash). Renaming a Plex album renames its folder; the symlinks inside are
relative to the folder, so they keep working. Plex may treat the renamed
folder as a new album, so anything set on it inside Plex is lost. Turning
Plex off for an album, or deleting it, removes its folder (both ask first).

Converted copies carry the original's metadata (EXIF, IPTC, XMP, GPS) plus
photomanagrr's own details: date taken (when it came from the file or you
set it — a file's modified time is never written as a date taken),
location, notes as the description, and tags and people as keywords. Plex
reads these for dates and tags. Changing a photo's details rewrites its
copies' metadata in the background; originals are never written to. Copies
made before this existed can be updated from Settings > Storage > "Write
details into converted copies".

A photo whose original disappears keeps its row, converted copy and album
memberships (including in Plex), and shows an "Original missing" badge in
the Library.

Re-editing a photo automatically re-points every album's symlink for that
photo at the new current derivative — you don't need to re-export
manually. If a Plex refresh URL/token is configured with auto-refresh on,
album exports trigger a library section refresh in Plex automatically
(fire-and-forget — a failed refresh doesn't fail the export job, since the
files landing on disk correctly is the actual success condition; Plex's
own periodic scan is the fallback).

### Backup / restore

Everything that matters — tags, people, albums, edit history, scan
metadata — lives in one SQLite file. `data/photomanagrr.sqlite` is the only
thing you need to back up:

```bash
make backup
```

This tars `./data` only. The derivatives and Plex-export directories under
`$FAMILY_MEDIA_HOST_PATH` are deliberately **not** backed up — they're
fully regenerable from the database plus your original files (re-scan,
then re-convert/re-export), so backing them up would just be wasted time
and space. You can also download the live database file directly from
Settings > Backup.

To restore: stop the container, replace `data/photomanagrr.sqlite` with
your backup, start the container again.

## Troubleshooting

- **Container won't start / "no such table" errors**: migrations run
  automatically in the container's `lifespan` startup — check
  `docker compose logs app` for the actual Alembic error. Running
  `make db-migrate` manually re-applies migrations against
  `backend/.env`'s `DATABASE_PATH`.
- **Healthcheck failing**: the healthcheck just hits `/api/health` with no
  dependencies — a failure almost always means the app process itself
  crashed on startup. Check `docker compose logs app`.
- **A library root doesn't show up in Settings > Library**: root discovery
  reads `LIBRARY_ROOT_<KEY>_CONTAINER_PATH` env vars at startup, so a new
  root needs both a `.env` entry and a restart (`docker compose up -d`)
  before Settings > Library > Scan will find it.
- **RAW/HEIC files fail to decode**: `rawpy` and `pillow-heif` ship their
  own bundled native libraries in their wheels, so this is unlikely to be a
  missing-system-package issue (unlike `exiftool`, which is the one real
  apt dependency). The photo is listed under Needs attention on the Jobs
  page; its activity entry has the actual decode error.
- **Plex doesn't show a new album**: confirm `FAMILY_MEDIA_HOST_PATH` in
  `.env` really is the same host directory (or a parent of it) that's
  mounted into your Plex container — if it's a different path entirely,
  Plex has no way to see the exported symlinks no matter how correct the
  album export is. Also check Plex's own library scan interval, or trigger
  one manually from Settings > Plex > "Refresh Plex now".
- **Settings > Logs**: *Activity* (`/settings/logs`) is the readable history — imports,
  edits, album and settings changes, failures — filterable by level,
  category, action, import stage/outcome and text, and linkable (e.g.
  `/settings/logs?runId=12` for one job's run). Photos, albums and people show their
  own recent activity too. It's kept for 90 days by default (set on the
  Activity cleanup task in Settings > Background tasks). *App logs* (`/settings/logs/app`) shows the server's last 2,000
  raw log lines, also readable at `GET /api/system/logs?level=&module=`
  without shell access.
- **Scheduled tasks**: Settings > Background tasks shows each task's
  schedule, next run, last result and duration, with Run now. The same
  status is at `GET /api/system/scheduled-tasks`.
- **Container logs**: `docker compose logs app` has everything — one JSON
  line per event with `level`, `module`, and fields like `reqId` (also
  returned to the browser as the `X-Request-ID` response header), `job` /
  `jobId` and `durationMs`. The first line after a restart is `startup`,
  with the version, git commit and effective config. Set `LOG_LEVEL=debug`
  in `.env` to also see every GET request and per-job progress lines, or
  `LOG_FORMAT=pretty` for human-readable output. Docker rotates the log at
  3 × 10 MB.

## Out of scope

Mobile app, facial recognition / ML auto-tagging, multi-user accounts,
authentication, video support. This is a single-household tool sized for
one archive, trusted network access only.
