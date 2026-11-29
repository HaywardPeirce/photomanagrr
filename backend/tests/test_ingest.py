import json
import time

from PIL import Image

from app.db.session import SessionLocal
from app.models import Activity, Job, LibraryRoot, Photo
from app.services import job_queue, scan_service
from app.services.activity import record_ingest


class _Ctx:
    """Stands in for JobContext in direct scan_library_root calls."""

    def __init__(self, trigger="manual"):
        self.job_id = None
        self.trigger = trigger
        self.partial = False
        self.summary = None

    def log(self, text):
        pass

    def set_progress(self, current, total, current_item=None):
        pass

    def set_summary(self, summary):
        self.summary = summary

    def mark_partial(self):
        self.partial = True


def _root(tmp_path) -> int:
    db = SessionLocal()
    try:
        root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        return root.id
    finally:
        db.close()


def _scan(root_id, trigger="manual") -> _Ctx:
    ctx = _Ctx(trigger)
    db = SessionLocal()
    try:
        scan_service.scan_library_root(db, db.get(LibraryRoot, root_id), ctx)
    finally:
        db.close()
    return ctx


def _entries() -> list[tuple[str, str, str]]:
    db = SessionLocal()
    try:
        rows = db.query(Activity).filter(Activity.action == "ingest").order_by(Activity.id).all()
        return [
            (json.loads(r.data)["stage"], json.loads(r.data)["outcome"], r.message) for r in rows
        ]
    finally:
        db.close()


def _clear_activity():
    db = SessionLocal()
    try:
        db.query(Activity).delete()
        db.commit()
    finally:
        db.close()


def _jpeg(path, color=(10, 20, 30)):
    Image.new("RGB", (4, 4), color=color).save(path, format="JPEG")


def test_manual_scan_records_detect_identify_match_and_summary(tmp_path):
    _jpeg(tmp_path / "a.jpg")
    root_id = _root(tmp_path)
    _scan(root_id)

    stages = [(stage, outcome) for stage, outcome, _ in _entries()]
    assert stages == [
        ("detect", "ok"),
        ("identify", "ok"),  # a generated JPEG has no EXIF date
        ("match", "ok"),
        ("summary", "ok"),
    ]
    assert _entries()[-1][2] == "Scanned Test: 1 new"


def test_rescan_skips_unchanged_files_without_reading_them(tmp_path, monkeypatch):
    _jpeg(tmp_path / "a.jpg")
    root_id = _root(tmp_path)
    _scan(root_id)
    _clear_activity()

    def no_hashing(path):
        raise AssertionError("an unchanged file was re-read")

    monkeypatch.setattr(scan_service, "_hash_file", no_hashing)
    ctx = _scan(root_id)
    assert ctx.summary == "1 unchanged"
    # A manual run still gets its summary; no per-file entries.
    assert [stage for stage, _, _ in _entries()] == ["summary"]

    _clear_activity()
    _scan(root_id, trigger="auto")
    assert _entries() == []  # an automatic run that did nothing isn't recorded


def test_changed_and_duplicate_files_say_why(tmp_path):
    _jpeg(tmp_path / "a.jpg")
    root_id = _root(tmp_path)
    _scan(root_id)
    _clear_activity()

    _jpeg(tmp_path / "a.jpg", color=(200, 0, 0))
    _scan(root_id)
    (match,) = [message for stage, _, message in _entries() if stage == "match"]
    assert match == "Content changed since the last scan (sha256 differs); importing again"

    _clear_activity()
    (tmp_path / "copy.jpg").write_bytes((tmp_path / "a.jpg").read_bytes())
    _scan(root_id)
    (match,) = [message for stage, _, message in _entries() if stage == "match"]
    assert match.startswith("Same content as photo #1 (a.jpg, sha256 match)")


def test_missing_and_ignored_files_are_reconciled(tmp_path):
    _jpeg(tmp_path / "a.jpg")
    _jpeg(tmp_path / "b.jpg")
    root_id = _root(tmp_path)
    _scan(root_id)
    # A "._" file imported before hidden files were skipped.
    (tmp_path / "._c.jpg").write_bytes(b"appledouble")
    db = SessionLocal()
    try:
        db.add(
            Photo(
                library_root_id=root_id,
                relative_path="._c.jpg",
                file_hash="x",
                size_bytes=11,
                format="JPG",
            )
        )
        db.commit()
    finally:
        db.close()
    _clear_activity()

    (tmp_path / "b.jpg").unlink()
    ctx = _scan(root_id)
    assert ctx.summary == "1 unchanged, 1 missing, 1 ignored"

    db = SessionLocal()
    try:
        ignored = db.query(Photo).filter(Photo.relative_path == "._c.jpg").one()
        missing = db.query(Photo).filter(Photo.relative_path == "b.jpg").one()
        assert ignored.is_missing and ignored.processing_status == "ignored"
        assert "hidden files" in ignored.processing_error
        assert missing.is_missing and missing.processing_status != "ignored"
    finally:
        db.close()
    reconciled = {message for stage, outcome, message in _entries() if stage == "detect"}
    assert reconciled == {
        "b.jpg is no longer in the library folder; marked missing",
        'Ignored ._c.jpg: hidden files (like macOS "._" metadata files) aren\'t photos',
    }


def test_repeated_failures_are_deduped_then_recovered(tmp_path):
    _jpeg(tmp_path / "a.jpg")
    root_id = _root(tmp_path)
    _scan(root_id)
    _clear_activity()

    db = SessionLocal()
    try:
        photo = db.query(Photo).one()
        for _ in range(3):
            record_ingest(
                db,
                "convert",
                "failed",
                "Couldn't convert",
                run_id=None,
                trigger="manual",
                photo=photo,
                processing_status="failed",
                error="Unsupported or corrupt image file.",
            )
        record_ingest(
            db,
            "convert",
            "ok",
            "Converted",
            run_id=None,
            trigger="manual",
            photo=photo,
            processing_status="ready",
        )
        rows = db.query(Activity).order_by(Activity.id).all()
        assert [json.loads(r.data)["outcome"] for r in rows] == ["failed", "recovered"]
        assert json.loads(rows[0].data)["attempts"] == 3
        assert json.loads(rows[1].data)["attempts"] == 4
        assert rows[0].level == "error"
        assert photo.processing_status == "ready"
    finally:
        db.close()


def _wait_for(job_type: str, timeout: float = 15) -> Job:
    db = SessionLocal()
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            db.expire_all()
            job = db.query(Job).filter(Job.type == job_type).order_by(Job.id.desc()).first()
            if job is not None and job.status not in job_queue.ACTIVE_STATUSES:
                return job
            time.sleep(0.1)
        raise AssertionError(f"{job_type} job didn't finish")
    finally:
        db.close()


def test_import_with_a_bad_file_is_partial_and_needs_attention(client, tmp_path):
    _jpeg(tmp_path / "good.jpg")
    (tmp_path / "bad.jpg").write_bytes(b"not an image")
    root_id = _root(tmp_path)

    client.post(f"/api/settings/library-roots/{root_id}/scan")
    job = _wait_for("import_convert")
    assert job.status == "partial"
    assert job.summary == "Converted 1 of 2, 1 failed"

    run = client.get("/api/activity", params={"run_id": job.id, "limit": 50}).json()["items"]
    stages = [(i["data"]["stage"], i["data"]["outcome"]) for i in reversed(run)]
    assert stages[0] == ("plan", "ok")
    assert ("convert", "failed") in stages
    assert ("convert", "ok") in stages
    assert ("place", "ok") in stages
    assert stages[-1] == ("summary", "partial")

    attention = client.get("/api/system/needs-attention").json()
    assert [item["relative_path"] for item in attention] == ["bad.jpg"]
    assert attention[0]["stage"] == "convert"
    assert attention[0]["error"] == "Unsupported or corrupt image file."

    timeline = client.get(
        "/api/activity",
        params={"run_id": job.id, "stage": "summary"},
    ).json()["items"]
    assert timeline[0]["level"] == "warn"
    assert timeline[0]["data"]["failures"][0]["path"] == "bad.jpg"
