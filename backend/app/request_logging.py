import time
import uuid

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.logging_setup import get_logger

logger = get_logger(__name__)

# Health checks (Docker hits it every 30s) and the UI's job-progress and
# log/activity-view polling would otherwise drown out everything else at debug.
_SKIP_PATHS = ("/api/health",)
_SKIP_GET_PREFIXES = ("/api/jobs", "/api/system/", "/api/activity")


def _should_skip(method: str, path: str) -> bool:
    return path in _SKIP_PATHS or (method == "GET" and path.startswith(_SKIP_GET_PREFIXES))


class RequestLoggingMiddleware:
    """One line per HTTP request with a reqId, which is also bound into the
    logging context so anything logged while handling the request carries it.
    Mutations and server errors log at info/error; plain GETs at debug."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope["method"]
        path = scope["path"]
        req_id = uuid.uuid4().hex[:8]
        status = 500
        start = time.perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", [])
                message["headers"].append((b"x-request-id", req_id.encode()))
            await send(message)

        with structlog.contextvars.bound_contextvars(reqId=req_id):
            try:
                await self.app(scope, receive, send_with_request_id)
            finally:
                # An unhandled exception leaves status at 500; uvicorn logs the
                # traceback itself, so it isn't repeated here.
                if not _should_skip(method, path):
                    duration_ms = round((time.perf_counter() - start) * 1000, 1)
                    if status >= 500:
                        log = logger.error
                    elif method in ("GET", "HEAD", "OPTIONS"):
                        log = logger.debug
                    else:
                        log = logger.info
                    log("request", method=method, path=path, status=status, durationMs=duration_ms)
