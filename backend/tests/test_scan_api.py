import time

from PIL import Image

from app.db.session import SessionLocal
from app.models import Job, LibraryRoot


def _make_root(tmp_path) -> int:
    db = SessionLocal()
    try:
        root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        db.refresh(root)
        return root.id
    finally:
        db.close()


def _wait_for_job_done(job_id, timeout=10):
    deadline = time.time() + timeout
    db = SessionLocal()
    try:
        while time.time() < deadline:
            db.expire_all()
            job = db.get(Job, job_id)
            if job.status in ("done", "failed"):
                return job
            time.sleep(0.1)
        raise TimeoutError(f"job {job_id} did not finish in time")
    finally:
        db.close()


def _wait_for_import_convert_job(root_id, timeout=10):
    deadline = time.time() + timeout
    db = SessionLocal()
    try:
        while time.time() < deadline:
            db.expire_all()
            job = (
                db.query(Job)
                .filter(Job.type == "import_convert", Job.target_id == root_id)
                .first()
            )
            if job is not None:
                return job.id
            time.sleep(0.1)
        raise TimeoutError("import_convert job was never enqueued")
    finally:
        db.close()


def test_scan_enqueues_separate_import_convert_job(client, tmp_path):
    Image.new("RGB", (4, 4), color=(120, 60, 200)).save(tmp_path / "photo.jpg", format="JPEG")
    root_id = _make_root(tmp_path)

    scan_response = client.post(f"/api/settings/library-roots/{root_id}/scan")
    assert scan_response.status_code == 200
    scan_job = scan_response.json()
    assert scan_job["type"] == "scan"

    scan_result = _wait_for_job_done(scan_job["id"])
    assert scan_result.status == "done"
    assert "Found 1 new/changed photo(s)." in scan_result.log_text

    import_convert_job_id = _wait_for_import_convert_job(root_id)
    convert_result = _wait_for_job_done(import_convert_job_id)
    assert convert_result.status == "done"
    assert convert_result.target_type == "library_root"
    assert "Converting 1 new photo(s)..." in convert_result.log_text

    photos_response = client.get("/api/photos")
    photo = photos_response.json()["items"][0]
    assert photo["current_derivative_id"] is not None
    assert photo["thumbnail_derivative_id"] is not None


def test_scan_does_not_enqueue_import_convert_when_nothing_new(client, tmp_path):
    Image.new("RGB", (4, 4), color=(120, 60, 200)).save(tmp_path / "photo.jpg", format="JPEG")
    root_id = _make_root(tmp_path)

    first_scan = client.post(f"/api/settings/library-roots/{root_id}/scan").json()
    _wait_for_job_done(first_scan["id"])
    _wait_for_import_convert_job(root_id)  # first scan's job, drained before the second scan

    second_scan = client.post(f"/api/settings/library-roots/{root_id}/scan").json()
    _wait_for_job_done(second_scan["id"])

    db = SessionLocal()
    try:
        import_convert_jobs = (
            db.query(Job).filter(Job.type == "import_convert", Job.target_id == root_id).count()
        )
        assert import_convert_jobs == 1  # only from the first scan, not the second
    finally:
        db.close()
