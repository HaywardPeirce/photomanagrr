from app.db.session import SessionLocal


def test_get_media_paths(client):
    response = client.get("/api/settings/media-paths")
    assert response.status_code == 200
    body = response.json()
    assert body["derivatives_dir"].endswith("photomanagrr/derivatives")
    assert body["plex_export_dir"].endswith("photomanagrr/plex-export")


def test_get_conversion_defaults(client):
    response = client.get("/api/settings/conversion-defaults")
    assert response.status_code == 200
    body = response.json()
    assert body["default_convert_format"] == "JPEG"
    assert body["default_convert_quality"] == 90


def test_update_conversion_defaults(client):
    response = client.patch(
        "/api/settings/conversion-defaults",
        json={"default_convert_format": "AVIF", "default_convert_quality": 70},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["default_convert_format"] == "AVIF"
    assert body["default_convert_quality"] == 70


def test_update_conversion_defaults_quality_out_of_range_rejected(client):
    response = client.patch(
        "/api/settings/conversion-defaults", json={"default_convert_quality": 150}
    )
    assert response.status_code == 422


def test_download_database_backup(client):
    response = client.get("/api/settings/backup/database")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.sqlite3"
    assert len(response.content) > 0


def test_storage_summary_empty_library(client):
    response = client.get("/api/settings/storage")
    assert response.status_code == 200
    body = response.json()
    # derivatives_bytes reflects the shared on-disk media directory (not
    # reset per-test the way the DB is), so it isn't necessarily 0 here --
    # what's actually test-isolated is the DB-backed counts/orphan count.
    assert isinstance(body["derivatives_bytes"], int)
    assert body["orphaned_derivative_count"] == 0
    assert set(body["derivative_counts"].keys()) == {
        "thumbnail",
        "preview",
        "viewable_conversion",
        "edit_render",
    }
    assert all(count == 0 for count in body["derivative_counts"].values())


def test_purge_unused_derivatives_enqueues_job(client):
    response = client.post("/api/settings/storage/purge-unused-derivatives")
    assert response.status_code == 200
    assert response.json()["type"] == "purge_derivatives"


def test_regenerate_thumbnails_enqueues_job(client):
    response = client.post("/api/settings/storage/regenerate-thumbnails")
    assert response.status_code == 200
    assert response.json()["type"] == "thumbnail_regen"


def test_list_app_logs_empty(client):
    response = client.get("/api/settings/logs")
    assert response.status_code == 200
    assert response.json() == []


def test_list_app_logs_filters_by_level(client):
    from app.models import AppLog

    db = SessionLocal()
    try:
        db.add(AppLog(level="ERROR", logger="test", message="boom"))
        db.add(AppLog(level="WARNING", logger="test", message="careful"))
        db.commit()
    finally:
        db.close()

    response = client.get("/api/settings/logs", params={"level": "error"})
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["message"] == "boom"
