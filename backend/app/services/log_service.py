import logging

import structlog

from app.db.session import SessionLocal
from app.models import AppLog


class DBLogHandler(logging.Handler):
    """Persists WARNING+ log records to app_logs for Settings > App logs --
    distinct from the per-job log_text on Job, which tracks user-triggered
    operations rather than general application health/errors."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            db = SessionLocal()
            try:
                db.add(
                    AppLog(level=record.levelname, logger=record.name, message=self.format(record))
                )
                db.commit()
            finally:
                db.close()
        except Exception:  # noqa: BLE001 - a logging handler must never raise
            self.handleError(record)


_CONTEXT_FIELDS = {"event", "level", "timestamp", "module", "logger", "exception"}


def _render_message(_logger, _method, event_dict: dict) -> str:
    """The row already has level/logger columns, so the message is the event
    text plus its fields as key=value. A logged exception adds its final
    line (type and message) inline and the full traceback after a blank line."""
    fields = " ".join(f"{k}={v}" for k, v in event_dict.items() if k not in _CONTEXT_FIELDS)
    message = f"{event_dict.get('event', '')} {fields}".strip()
    if traceback := event_dict.get("exception"):
        message = f"{message} error={traceback.strip().splitlines()[-1]}\n\n{traceback.strip()}"
    return message


def install_db_log_handler() -> None:
    root_logger = logging.getLogger()
    if any(isinstance(h, DBLogHandler) for h in root_logger.handlers):
        return
    handler = DBLogHandler(level=logging.WARNING)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                _render_message,
            ],
        )
    )
    root_logger.addHandler(handler)
