import io
import json
import logging

import httpx
import pytest

from app.db.session import SessionLocal
from app.logging_setup import build_formatter, get_logger
from app.models import AppLog
from app.services import job_queue
from app.services.log_service import DBLogHandler
from app.services.plex_service import _describe


@pytest.fixture
def captured_logs():
    """Attaches a JSON handler to the root logger and returns a function that
    parses everything it has seen so far."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(build_formatter("json"))
    root = logging.getLogger()
    previous_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]
    root.removeHandler(handler)
    root.setLevel(previous_level)


def test_startup_migrations_keep_app_logging(client):
    # Regression: alembic/env.py's fileConfig() used to replace the root
    # handlers (dropping DBLogHandler) and disable every existing logger.
    assert any(isinstance(h, DBLogHandler) for h in logging.getLogger().handlers)
    assert not logging.getLogger(job_queue.__name__).disabled


def test_structured_fields_and_redaction(captured_logs):
    get_logger("app.services.example").info(
        "plex call", token="abc123", nested={"password": "hunter2", "ok": 1}
    )
    (entry,) = captured_logs()
    assert entry["event"] == "plex call"
    assert entry["module"] == "example"
    assert entry["level"] == "info"
    assert entry["token"] == "***"
    assert entry["nested"] == {"password": "***", "ok": 1}


def test_critical_is_reported_as_fatal(captured_logs):
    get_logger("app.test").critical("going down")
    assert captured_logs()[0]["level"] == "fatal"


def test_stdlib_loggers_get_module_field(captured_logs):
    logging.getLogger("uvicorn.error").warning("server %s", "hiccup")
    (entry,) = captured_logs()
    assert entry["module"] == "uvicorn"
    assert entry["event"] == "server hiccup"


def test_request_logging(client, captured_logs):
    get_response = client.get("/api/albums")
    post_response = client.post("/api/albums", json={"name": "Logged"})
    client.get("/api/health")

    requests = [e for e in captured_logs() if e["event"] == "request"]
    assert [(e["method"], e["path"], e["level"]) for e in requests] == [
        ("GET", "/api/albums", "debug"),
        ("POST", "/api/albums", "info"),
    ]
    assert requests[1]["status"] == post_response.status_code
    assert requests[0]["reqId"] == get_response.headers["x-request-id"]
    assert isinstance(requests[0]["durationMs"], float)


def test_db_log_handler_renders_fields(client):
    get_logger("app.services.example").warning("disk low", freeMb=12)
    db = SessionLocal()
    try:
        row = db.query(AppLog).one()
    finally:
        db.close()
    assert row.level == "WARNING"
    assert row.logger == "app.services.example"
    assert row.message == "disk low freeMb=12"


def test_describe_http_error_strips_query_and_trims_body():
    request = httpx.Request("GET", "http://plex:32400/library/sections/1/refresh?X-Plex-Token=s")
    response = httpx.Response(401, request=request, text="x" * 2000)
    exc = httpx.HTTPStatusError("Unauthorized", request=request, response=response)

    fields = _describe(exc)
    assert fields["status"] == 401
    assert fields["statusText"] == "Unauthorized"
    assert fields["url"] == "http://plex:32400/library/sections/1/refresh"
    assert len(fields["body"]) == 500


def test_worker_crash_requests_shutdown_but_stop_does_not(monkeypatch, captured_logs):
    import asyncio

    calls = []
    monkeypatch.setattr(job_queue, "request_shutdown", lambda: calls.append(True))

    async def crash():
        raise RuntimeError("queue bug")

    async def scenario():
        task = asyncio.create_task(crash())
        monkeypatch.setattr(job_queue, "_worker_task", task)
        await asyncio.gather(task, return_exceptions=True)
        job_queue._on_worker_exit(task)
        # The same failure after stop_worker() detached the task is ignored.
        monkeypatch.setattr(job_queue, "_worker_task", None)
        job_queue._on_worker_exit(task)

    asyncio.run(scenario())
    assert calls == [True]
    assert [e["level"] for e in captured_logs() if e["event"] == "job worker crashed"] == ["fatal"]


def test_db_log_handler_renders_exceptions(client):
    try:
        raise ValueError("cannot identify image file")
    except ValueError:
        get_logger("app.services.job_queue").exception("job failed", jobId=7)
    db = SessionLocal()
    try:
        message = db.query(AppLog).one().message
    finally:
        db.close()
    first_line, _, traceback = message.partition("\n\n")
    assert first_line == "job failed jobId=7 error=ValueError: cannot identify image file"
    assert "exc_info" not in first_line
    assert traceback.startswith("Traceback (most recent call last):")
