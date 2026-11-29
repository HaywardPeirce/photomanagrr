import logging
import os
import signal
import subprocess
import sys
import threading
from importlib.metadata import PackageNotFoundError, version
from typing import Any, TextIO

import structlog

from app.log_buffer import buffer_handler, build_buffer_formatter

# Field names that are always masked, wherever they appear in an event
# (including nested dicts) -- see ai-project-standards logging/requirements.md.
_REDACT_KEYS = {
    "apikey",
    "api_key",
    "password",
    "token",
    "plex_token",
    "secret",
    "session_secret",
    "authorization",
    "cookie",
}
_REDACTED = "***"


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    return structlog.stdlib.get_logger(name)


def app_version() -> str:
    try:
        return version("photomanagrr-backend")
    except PackageNotFoundError:
        return "unknown"


def git_sha() -> str:
    """GIT_SHA is baked into the image at build time (see Dockerfile); in
    local dev there's no such env var, so ask git directly."""
    if sha := os.environ.get("GIT_SHA"):
        return sha[:7]
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return result.stdout.strip() or "unknown"


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _REDACTED if k.lower() in _REDACT_KEYS else _redact(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_redact(v) for v in value]
    return value


def _redact_secrets(_logger, _method, event_dict: dict) -> dict:
    return _redact(event_dict)


def _add_module(_logger, _method, event_dict: dict) -> dict:
    """The module goes in a field rather than a message prefix. App loggers
    are named by __name__ (app.services.job_queue -> job_queue); third-party
    loggers (uvicorn, alembic, sqlalchemy.engine) keep their own name."""
    name = event_dict.pop("logger", None) or ""
    if "module" not in event_dict:
        if name.startswith("app."):
            name = name.rsplit(".", 1)[-1]
        elif name == "uvicorn.error":
            name = "uvicorn"
        event_dict["module"] = name
    return event_dict


def _fatal_level_name(_logger, _method, event_dict: dict) -> dict:
    # Python calls it CRITICAL; the standard's level vocabulary calls it fatal.
    if event_dict.get("level") == "critical":
        event_dict["level"] = "fatal"
    return event_dict


_SHARED_PROCESSORS = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_logger_name,
    structlog.stdlib.add_log_level,
    _fatal_level_name,
    _add_module,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
    structlog.stdlib.PositionalArgumentsFormatter(),
    _redact_secrets,
]


def build_formatter(log_format: str) -> structlog.stdlib.ProcessorFormatter:
    if log_format == "json":
        tail = [structlog.processors.dict_tracebacks, structlog.processors.JSONRenderer()]
    else:
        tail = [structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty())]
    return structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=_SHARED_PROCESSORS,
        processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, *tail],
    )


def configure_logging(
    level: str = "info", log_format: str = "pretty", stream: TextIO | None = None
):
    """Routes every log record -- our own structlog loggers and third-party
    stdlib ones (uvicorn, alembic, sqlalchemy) alike -- through one stdout
    handler, plus the in-memory buffer behind GET /api/system/logs. Replaces
    whatever handlers the root logger already had."""
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *_SHARED_PROCESSORS,
            structlog.processors.StackInfoRenderer(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(build_formatter(log_format))
    root = logging.getLogger()
    buffer_handler.setFormatter(build_buffer_formatter(_SHARED_PROCESSORS))
    root.handlers = [handler, buffer_handler]
    root.setLevel(level.upper())

    # Uvicorn installs its own handlers before importing the app; hand its
    # records to the root handler instead. The access log is dropped in
    # favour of app.request_logging, which adds reqId and durationMs.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers = []
    access_logger.propagate = False

    _install_fatal_hooks()


def _install_fatal_hooks() -> None:
    """An uncaught exception anywhere is logged at fatal and the process
    exits, so Docker's restart policy brings the container back instead of
    it limping along half-dead."""
    logger = get_logger(__name__)

    def excepthook(exc_type, exc, tb):
        logger.critical("uncaught exception", exc_info=(exc_type, exc, tb))
        sys.exit(1)

    def thread_excepthook(args: threading.ExceptHookArgs):
        if args.exc_type is SystemExit:
            return
        logger.critical(
            "uncaught exception in thread",
            thread=args.thread.name if args.thread else None,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        os._exit(1)

    sys.excepthook = excepthook
    threading.excepthook = thread_excepthook


def request_shutdown() -> None:
    """Asks uvicorn for a graceful shutdown (same path as `docker stop`), for
    background failures the app can't recover from on its own."""
    os.kill(os.getpid(), signal.SIGTERM)
