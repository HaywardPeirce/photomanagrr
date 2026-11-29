def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_tests_never_load_the_dev_env_file():
    # Regression: backend/.env registered a dev machine's real library folders
    # as roots in the test database, so "scan every root" read real photos.
    from app.config import get_settings

    assert get_settings().library_roots == []
