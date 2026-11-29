import io
import json
import logging
import time
from datetime import timedelta

import pytest

from app.db.session import SessionLocal
from app.db.utcnow import utcnow
from app.logging_setup import build_formatter
from app.models import Activity, Job
from app.services import job_queue
from app.services.activity import prune_activity, record_activity


@pytest.fixture
def stdout_lines():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(build_formatter("json"))
    logging.getLogger().addHandler(handler)
    yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]
    logging.getLogger().removeHandler(handler)


def _rows(**filters) -> list[Activity]:
    db = SessionLocal()
    try:
        return db.query(Activity).filter_by(**filters).order_by(Activity.id).all()
    finally:
        db.close()


def _wait_for_job(job_id: int, timeout: float = 10) -> str:
    db = SessionLocal()
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            db.expire_all()
            job = db.get(Job, job_id)
            if job.status not in job_queue.ACTIVE_STATUSES:
                return job.status
            time.sleep(0.1)
        return "timeout"
    finally:
        db.close()


def test_record_activity_writes_row_and_matching_stdout_line(stdout_lines):
    db = SessionLocal()
    try:
        record_activity(
            db, "album_created", "Created album", entity=("album", 3), data={"mode": "x"}
        )
    finally:
        db.close()

    (row,) = _rows()
    assert (row.level, row.category, row.action) == ("info", "album", "album_created")
    assert (row.entity_type, row.entity_id) == ("album", 3)
    assert json.loads(row.data) == {"mode": "x"}
    (line,) = [e for e in stdout_lines() if e["event"] == "activity"]
    assert line["action"] == "album_created"
    assert line["entityId"] == 3
    assert line["mode"] == "x"


def test_unregistered_action_is_rejected():
    db = SessionLocal()
    try:
        with pytest.raises(KeyError):
            record_activity(db, "not_an_action", "nope")
    finally:
        db.close()


def test_album_changes_are_recorded(client):
    album = client.post("/api/albums", json={"name": "Trips"}).json()
    client.patch(f"/api/albums/{album['id']}", json={"name": "Road trips"})
    client.patch(f"/api/albums/{album['id']}", json={"name": "Road trips"})  # no change
    client.delete(f"/api/albums/{album['id']}")

    assert [(r.action, r.message) for r in _rows(entity_type="album")] == [
        ("album_created", 'Created album "Trips"'),
        ("album_updated", 'Renamed album "Trips" to "Road trips"'),
        ("album_deleted", 'Deleted album "Road trips"'),
    ]


def test_settings_change_never_records_the_plex_token(client):
    client.patch("/api/settings/plex", json={"plex_token": "s3cret", "plex_section_id": "2"})
    (row,) = _rows(action="settings_changed")
    assert "s3cret" not in row.data
    assert json.loads(row.data)["changes"]["plex_token"] == {"changed": True}


def test_list_filters_and_pages(client):
    db = SessionLocal()
    try:
        record_activity(db, "album_created", "first one")
        record_activity(db, "job_failed", "a failure")
        record_activity(db, "person_created", "second one")
    finally:
        db.close()

    def messages(**params):
        return [i["message"] for i in client.get("/api/activity", params=params).json()["items"]]

    assert messages() == ["second one", "a failure", "first one"]
    assert messages(level="warn") == ["a failure"]
    assert messages(action="person_created") == ["second one"]
    assert messages(q="ONE") == ["second one", "first one"]
    assert messages(action="bogus") == ["second one", "a failure", "first one"]

    page = client.get("/api/activity", params={"limit": 2}).json()
    assert page["next_before_id"] is not None
    rest = client.get(
        "/api/activity", params={"limit": 2, "before_id": page["next_before_id"]}
    ).json()
    assert [i["message"] for i in rest["items"]] == ["first one"]
    assert rest["next_before_id"] is None


def test_entity_timeline_includes_bulk_actions(client):
    db = SessionLocal()
    try:
        record_activity(db, "photo_tagged", "direct", entity=("photo", 5))
        record_activity(db, "photo_tagged", "bulk", data={"photoIds": [4, 5, 6]})
        record_activity(db, "photo_tagged", "other bulk", data={"photoIds": [7, 15]})
        record_activity(db, "photo_person_added", "person", data={"personId": 5})
    finally:
        db.close()

    body = client.get("/api/activity", params={"entity_type": "photo", "entity_id": 5}).json()
    assert [i["message"] for i in body["items"]] == ["bulk", "direct"]


def test_actions_registry_endpoint(client):
    body = client.get("/api/activity/actions").json()
    assert body["actions"]["ingest"]["category"] == "library"
    assert "library" in body["categories"]
    assert body["outcomes"] == ["ok", "skipped", "partial", "failed", "planned", "recovered"]


def test_prune_deletes_only_old_rows():
    db = SessionLocal()
    try:
        old = record_activity(db, "album_created", "old")
        old.created_at = utcnow() - timedelta(days=91)
        db.commit()
        record_activity(db, "album_created", "new")
        assert prune_activity(db, 90) == 1
        assert prune_activity(db, 90) == 0
    finally:
        db.close()
    assert [r.message for r in _rows()] == ["new"]


def test_cleanup_job_records_only_when_it_deleted_something(client):
    db = SessionLocal()
    try:
        job_id = job_queue.enqueue_job(db, "activity_cleanup").id
    finally:
        db.close()
    assert _wait_for_job(job_id) == "done"
    assert _rows(action="activity_pruned") == []

    db = SessionLocal()
    try:
        old = record_activity(db, "album_created", "old")
        old.created_at = utcnow() - timedelta(days=200)
        db.commit()
        job_id = job_queue.enqueue_job(db, "activity_cleanup").id
    finally:
        db.close()
    assert _wait_for_job(job_id) == "done"
    (row,) = _rows(action="activity_pruned")
    assert row.message == "Deleted 1 activity entries older than 90 days"


def test_failed_job_is_recorded(client):
    async def boom(ctx):
        raise ValueError("kaput")

    job_queue.register_handler("test_boom", boom)
    db = SessionLocal()
    try:
        job_id = job_queue.enqueue_job(db, "test_boom").id
    finally:
        db.close()
    assert _wait_for_job(job_id) == "failed"
    (row,) = _rows(action="job_failed")
    assert row.level == "error"
    assert row.message == "test_boom failed: kaput"
    assert (row.entity_type, row.entity_id) == ("job", job_id)
