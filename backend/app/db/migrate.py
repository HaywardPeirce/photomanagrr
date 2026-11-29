from pathlib import Path

from alembic.config import Config

from alembic import command
from app.logging_setup import get_logger

logger = get_logger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent


def get_alembic_config() -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    # In-process runs keep the app's logging setup; alembic/env.py only
    # applies alembic.ini's [loggers] config for the standalone CLI.
    config.attributes["configure_logger"] = False
    return config


def run_migrations() -> None:
    """Applies any pending Alembic migrations at startup. Idempotent (a no-op
    once the DB is already at head) -- this is what lets `docker compose up`
    work on a genuinely first-run (empty) database without a separate manual
    migration step the user has to remember."""
    logger.info("applying database migrations")
    command.upgrade(get_alembic_config(), "head")
