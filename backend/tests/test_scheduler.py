import asyncio
from datetime import datetime, timedelta, timezone

from PIL import Image

from app.db.session import SessionLocal
from app.models import Job, LibraryRoot, ScheduledTaskRun
from app.services import scheduler, settings_service

_PST = timezone(timedelta(hours=-8))


def test_next_run_is_today_or_tomorrow():
    task = scheduler.TASKS_BY_KEY["nightly_rescan"]  # 03:00
    before = datetime(2026, 11, 29, 2, 59, tzinfo=_PST)
    at = datetime(2026, 11, 29, 3, 0, tzinfo=_PST)
    after = datetime(2026, 11, 29, 14, 0, tzinfo=_PST)
    assert scheduler.next_run_after(before, task) == datetime(2026, 11, 29, 3, 0, tzinfo=_PST)
    assert scheduler.next_run_after(at, task) == datetime(2026, 11, 30, 3, 0, tzinfo=_PST)
    assert scheduler.next_run_after(after, task) == datetime(2026, 11, 30, 3, 0, tzinfo=_PST)


def test_finished_status_rolls_up_job_results():
    def jobs(*statuses):
        return [
            Job(status=s, summary=f"{s} summary", error_text=f"{s} error\ntrace") for s in statuses
        ]

    assert scheduler._finished_status(jobs("done", "done")) == ("done", None)
    assert scheduler._finished_status(jobs("done", "partial")) == ("partial", "partial summary")
    assert scheduler._finished_status(jobs("partial", "failed")) == ("failed", "failed error")


def _root(tmp_path) -> int:
    Image.new("RGB", (4, 4)).save(tmp_path / "a.jpg", format="JPEG")
    db = SessionLocal()
    try:
        root = LibraryRoot(root_key="TEST", label="Test", container_path=str(tmp_path))
        db.add(root)
        db.commit()
        return root.id
    finally:
        db.close()


def test_automatic_rescan_is_skipped_while_disabled(client, tmp_path):
    _root(tmp_path)
    asyncio.run(scheduler.run_task(scheduler.TASKS_BY_KEY["nightly_rescan"], "auto"))
    db = SessionLocal()
    try:
        assert db.query(Job).count() == 0
        assert db.get(ScheduledTaskRun, "nightly_rescan") is None
    finally:
        db.close()


def test_enabled_rescan_queues_auto_scans_and_records_status(client, tmp_path):
    root_id = _root(tmp_path)
    db = SessionLocal()
    try:
        settings_service.get_app_settings(db).nightly_rescan_enabled = True
        db.commit()
    finally:
        db.close()

    asyncio.run(scheduler.run_task(scheduler.TASKS_BY_KEY["nightly_rescan"], "auto"))

    db = SessionLocal()
    try:
        scan = db.query(Job).filter(Job.type == "scan").one()
        assert (scan.target_id, scan.trigger, scan.status) == (root_id, "auto", "done")
        # The conversion it chains inherits the trigger.
        assert db.query(Job).filter(Job.type == "import_convert").one().trigger == "auto"
        run = db.get(ScheduledTaskRun, "nightly_rescan")
        assert run.last_status == "done"
        assert run.last_job_ids == str(scan.id)
        assert run.last_duration_ms is not None
    finally:
        db.close()


def test_scheduled_tasks_endpoint(client):
    tasks = {t["key"]: t for t in client.get("/api/system/scheduled-tasks").json()}
    assert tasks["activity_cleanup"]["schedule"] == "Daily at 03:30"
    assert tasks["activity_cleanup"]["enabled"] is True
    assert tasks["activity_cleanup"]["next_run_at"] is not None
    assert "03:30" in tasks["activity_cleanup"]["next_run_local"]
    assert tasks["nightly_rescan"]["enabled"] is False
    assert tasks["nightly_rescan"]["next_run_at"] is None
    assert client.post("/api/system/scheduled-tasks/nope/run").status_code == 404


def test_run_now_records_a_manual_run(client):
    response = client.post("/api/system/scheduled-tasks/activity_cleanup/run")
    assert response.status_code == 202
    for _ in range(100):
        task = next(
            t
            for t in client.get("/api/system/scheduled-tasks").json()
            if t["key"] == "activity_cleanup"
        )
        if task["last_status"] not in (None, "running"):
            break
        asyncio.run(asyncio.sleep(0.1))
    assert task["last_status"] == "done"
    db = SessionLocal()
    try:
        assert db.query(Job).filter(Job.type == "activity_cleanup").one().trigger == "manual"
    finally:
        db.close()


def test_interrupted_runs_are_marked_failed():
    db = SessionLocal()
    try:
        db.add(ScheduledTaskRun(key="activity_cleanup", last_status="running"))
        db.commit()
        scheduler.reset_interrupted_runs(db)
        run = db.get(ScheduledTaskRun, "activity_cleanup")
        assert run.last_status == "failed"
        assert run.last_error == "Server restarted while this task was running."
    finally:
        db.close()
