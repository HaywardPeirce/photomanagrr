import itertools
import json
import logging
import threading
from collections import deque

import structlog

# See ai-project-standards logging/requirements.md section 5: the last ~2000
# stdout entries, kept in memory so a deployed instance can be debugged from
# the UI (or by an agent through the read-only API) without shell access.
BUFFER_SIZE = 2000

# Severity order of the level names our formatter emits (critical is
# already renamed to fatal by logging_setup._fatal_level_name).
LEVEL_ORDER = {"trace": 0, "debug": 1, "info": 2, "warning": 3, "error": 4, "fatal": 5}
_LEVEL_ALIASES = {"warn": "warning", "critical": "fatal"}


class RingBufferHandler(logging.Handler):
    """Holds each record as the same structured dict the JSON stdout line
    contains (redaction included), plus a monotonically increasing `seq`."""

    def __init__(self, capacity: int = BUFFER_SIZE):
        super().__init__()
        self._entries: deque[dict] = deque(maxlen=capacity)
        self._lock = threading.Lock()
        self._seq = itertools.count(1)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            entry = json.loads(self.format(record))
            with self._lock:
                entry["seq"] = next(self._seq)
                self._entries.append(entry)
        except Exception:  # noqa: BLE001 - a logging handler must never raise
            self.handleError(record)

    def entries(
        self, level: str | None = None, module: str | None = None, limit: int = BUFFER_SIZE
    ) -> list[dict]:
        """Newest first. `level` is a minimum severity; `module` an exact match."""
        min_rank = LEVEL_ORDER.get(normalize_level(level), 0) if level else 0
        with self._lock:
            snapshot = list(self._entries)
        matches = (
            e
            for e in reversed(snapshot)
            if LEVEL_ORDER.get(e.get("level", ""), 0) >= min_rank
            and (not module or e.get("module") == module)
        )
        return list(itertools.islice(matches, limit))

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


def normalize_level(level: str) -> str:
    level = level.lower()
    return _LEVEL_ALIASES.get(level, level)


def build_buffer_formatter(shared_processors: list) -> structlog.stdlib.ProcessorFormatter:
    # format_exc_info keeps a traceback as one readable string, which is what
    # the raw view shows; stdout's JSON uses dict_tracebacks instead.
    return structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(default=str),
        ],
    )


buffer_handler = RingBufferHandler()
