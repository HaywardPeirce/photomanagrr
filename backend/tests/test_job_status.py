from collections import Counter

from PIL import Image

from app.db.session import SessionLocal
from app.models import Job, LibraryRoot
from app.services import job_queue
from app.services.scan_service import scan_library_root, summarize_scan


def _make_root(tmp_path) -> int:
    db = SessionLocal()
    try:
        root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        return root.id
    finally:
        db.close()


def _add_job(**fields) -> int:
    db = SessionLocal()
    try:
        job = Job(**fields)
        db.add(job)
        db.commit()
        return job.id
    finally:
        db.close()


class _RecordingCtx:
    job_id = None
    trigger = "manual"

    def __init__(self):
        self.progress = []
        self.summary = None
        self.partial = False

    def mark_partial(self) -> None:
        self.partial = True

    def log(self, text: str) -> None:
        pass

    def set_progress(self, current, total, current_item=None) -> None:
        self.progress.append((current, total, current_item))

    def set_summary(self, summary: str) -> None:
        self.summary = summary


def test_scan_returns_running_job_instead_of_queuing_another(client, tmp_path):
    root_id = _make_root(tmp_path)
    running_id = _add_job(
        type="scan", status="running", target_type="library_root", target_id=root_id
    )

    response = client.post(f"/api/settings/library-roots/{root_id}/scan")

    assert response.status_code == 200
    assert response.json()["id"] == running_id
    db = SessionLocal()
    try:
        assert db.query(Job).filter(Job.type == "scan").count() == 1
    finally:
        db.close()


def test_scan_dedupe_is_scoped_to_the_root(client, tmp_path):
    root_id = _make_root(tmp_path)
    _add_job(type="scan", status="running", target_type="library_root", target_id=root_id + 1)
    _add_job(type="scan", status="done", target_type="library_root", target_id=root_id)

    response = client.post(f"/api/settings/library-roots/{root_id}/scan")

    db = SessionLocal()
    try:
        assert db.query(Job).filter(Job.type == "scan").count() == 3
        assert db.get(Job, response.json()["id"]).target_id == root_id
    finally:
        db.close()


def test_storage_jobs_are_deduped(client):
    running_id = _add_job(type="thumbnail_regen", status="queued")
    response = client.post("/api/settings/storage/regenerate-thumbnails")
    assert response.json()["id"] == running_id


def test_non_dedupe_jobs_always_queue(client):
    db = SessionLocal()
    try:
        first = job_queue.enqueue_job(db, "convert", target_type="photo", target_id=1)
        second = job_queue.enqueue_job(db, "convert", target_type="photo", target_id=1)
        assert first.id != second.id
    finally:
        db.close()


def test_list_jobs_filters_by_target_and_multiple_statuses(client):
    wanted = _add_job(type="scan", status="running", target_type="library_root", target_id=7)
    queued = _add_job(type="scan", status="queued", target_type="library_root", target_id=7)
    _add_job(type="scan", status="done", target_type="library_root", target_id=7)
    _add_job(type="scan", status="running", target_type="library_root", target_id=8)

    response = client.get(
        "/api/jobs",
        params={"status": "queued,running", "target_type": "library_root", "target_id": 7},
    )

    assert sorted(j["id"] for j in response.json()) == sorted([wanted, queued])


def test_scan_reports_summary_and_current_item(tmp_path):
    Image.new("RGB", (4, 4)).save(tmp_path / "a.jpg", format="JPEG")
    (tmp_path / "broken.jpg").symlink_to(tmp_path / "does-not-exist.jpg")
    root_id = _make_root(tmp_path)

    db = SessionLocal()
    try:
        root = db.get(LibraryRoot, root_id)
        ctx = _RecordingCtx()
        scan_library_root(db, root, ctx)
        # An unreadable file isn't a deliberate skip: it makes the scan partial.
        assert ctx.summary == "1 new, 1 unreadable"
        assert ctx.partial
        assert ctx.progress[-1] == (2, 2, None)

        (tmp_path / "broken.jpg").unlink()
        (tmp_path / "a.jpg").unlink()
        ctx = _RecordingCtx()
        scan_library_root(db, root, ctx)
        assert ctx.summary == "1 missing"
    finally:
        db.close()


def test_summarize_scan_omits_zero_counts():
    assert summarize_scan(Counter(new=3, unchanged=140)) == "3 new, 140 unchanged"
    assert summarize_scan(Counter()) == "No image files found"


def test_interrupted_jobs_clear_current_item(client):
    job_id = _add_job(type="scan", status="running", current_item="slides/a.tif")
    db = SessionLocal()
    try:
        job_queue.reset_interrupted_jobs(db)
        job = db.get(Job, job_id)
        assert job.status == "interrupted"
        assert job.current_item is None
    finally:
        db.close()
