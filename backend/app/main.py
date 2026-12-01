from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import (
    activity,
    albums,
    derivatives,
    folder_albums,
    health,
    jobs,
    people,
    photos,
    system,
    tags,
)
from app.api import settings as settings_api
from app.config import get_settings
from app.db.migrate import run_migrations
from app.db.session import SessionLocal
from app.logging_setup import app_version, configure_logging, get_logger, git_sha
from app.models import Base  # noqa: F401  (import registers all models with the ORM mapper)
from app.request_logging import RequestLoggingMiddleware
from app.services import conversion_service, job_queue, library_root_service, scheduler
from app.workers import handlers as job_handlers

settings = get_settings()
# At import time rather than in lifespan: uvicorn has already installed its
# own logging config by the time it imports this module, and this overrides
# it before anything else gets a chance to log.
configure_logging(settings.log_level, settings.log_format)
logger = get_logger(__name__)


def _log_startup() -> None:
    logger.info(
        "startup",
        version=app_version(),
        gitSha=git_sha(),
        logLevel=settings.log_level,
        logFormat=settings.log_format,
        databasePath=settings.database_path,
        familyMediaPath=settings.family_media_container_path,
        libraryRoots={root.key: root.container_path for root in settings.library_roots},
        corsOrigins=settings.backend_cors_origins,
        exiftoolPath=settings.exiftool_path,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    _log_startup()
    run_migrations()
    job_handlers.register_all()
    db = SessionLocal()
    try:
        library_root_service.reconcile_library_roots(db)
        job_queue.reset_interrupted_jobs(db)
        conversion_service.fail_interrupted_processing(db)
        scheduler.reset_interrupted_runs(db)
    finally:
        db.close()
    job_queue.start_worker()
    scheduler.start()
    logger.info("ready")
    yield
    logger.info("shutdown")
    scheduler.stop()
    job_queue.stop_worker()


app = FastAPI(title="photomanagrr", version=app_version(), lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.backend_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Added last so it's outermost: it sees every request, including CORS preflights.
app.add_middleware(RequestLoggingMiddleware)

app.include_router(health.router, prefix="/api")
app.include_router(photos.router, prefix="/api")
app.include_router(albums.router, prefix="/api")
app.include_router(folder_albums.router, prefix="/api")
app.include_router(derivatives.router, prefix="/api")
app.include_router(tags.router, prefix="/api")
app.include_router(people.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(settings_api.router, prefix="/api")
app.include_router(system.router, prefix="/api")
app.include_router(activity.router, prefix="/api")

# In production the frontend is built into this directory by the Docker image
# (see Dockerfile). In local dev it won't exist -- run the Vite dev server
# separately instead (`make dev`).
_frontend_dist = Path(__file__).resolve().parent.parent / "frontend_dist"
if _frontend_dist.is_dir():
    app.mount("/assets", StaticFiles(directory=_frontend_dist / "assets"), name="assets")

    # A plain StaticFiles mount has no SPA fallback: it 404s on client-side
    # routes like /library/42 that don't correspond to a real file, which
    # breaks direct navigation and page refresh on those routes. This
    # catch-all serves the actual file when one exists and falls back to
    # index.html otherwise, letting react-router handle the path client-side.
    # Registered last so it never shadows the /api/* routers above.
    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str) -> FileResponse:
        candidate = _frontend_dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_frontend_dist / "index.html")
