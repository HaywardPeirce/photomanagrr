import io
import json
import logging

import httpx
import pytest

from app.log_buffer import RingBufferHandler, buffer_handler
from app.logging_setup import build_formatter, get_logger
from app.services import job_queue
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
    # handlers and disable every existing logger.
    assert buffer_handler in logging.getLogger().handlers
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


@pytest.fixture
def clean_buffer():
    buffer_handler.clear()
    yield buffer_handler
    buffer_handler.clear()


def test_buffer_keeps_structured_redacted_entries(clean_buffer):
    get_logger("app.services.example").warning("disk low", freeMb=12, token="abc123")
    (entry,) = clean_buffer.entries()
    assert entry["event"] == "disk low"
    assert entry["module"] == "example"
    assert entry["level"] == "warning"
    assert entry["freeMb"] == 12
    assert entry["token"] == "***"
    assert isinstance(entry["seq"], int)
    assert "timestamp" in entry


def test_buffer_renders_exceptions_as_text(clean_buffer):
    try:
        raise ValueError("cannot identify image file")
    except ValueError:
        get_logger("app.services.job_queue").exception("job failed", jobId=7)
    (entry,) = clean_buffer.entries()
    assert entry["jobId"] == 7
    assert entry["exception"].startswith("Traceback (most recent call last):")
    assert entry["exception"].rstrip().endswith("ValueError: cannot identify image file")
    assert "exc_info" not in entry


def test_buffer_is_capped_and_newest_first():
    handler = RingBufferHandler(capacity=3)
    handler.setFormatter(logging.Formatter('{"event": "%(message)s", "level": "info"}'))
    for i in range(5):
        handler.handle(logging.makeLogRecord({"msg": f"line {i}", "levelno": logging.INFO}))
    assert [e["event"] for e in handler.entries()] == ["line 4", "line 3", "line 2"]
    assert [e["seq"] for e in handler.entries(limit=2)] == [5, 4]


def test_system_logs_endpoint_filters(client, clean_buffer):
    log = get_logger("app.services.example")
    log.info("routine")
    log.warning("careful")
    get_logger("app.services.other").error("boom")

    # The test client's own httpx request lines land in the buffer too.
    def events(**params):
        body = client.get("/api/system/logs", params=params).json()
        return [e["event"] for e in body if e["module"] in ("example", "other")]

    assert events(level="warn") == ["boom", "careful"]

    assert events(module="example") == ["careful", "routine"]
    assert events(level="error", limit=1) == ["boom"]

    assert client.get("/api/system/logs", params={"limit": 0}).status_code == 422


def test_system_logs_polling_is_not_logged(client, clean_buffer):
    client.get("/api/system/logs")
    assert not [e for e in clean_buffer.entries() if e.get("path") == "/api/system/logs"]
