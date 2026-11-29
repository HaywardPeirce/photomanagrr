from app.services import plex_service


def test_get_plex_settings_defaults(client):
    response = client.get("/api/settings/plex")
    assert response.status_code == 200
    body = response.json()
    assert body["plex_base_url"] is None
    assert body["has_token"] is False
    assert body["plex_auto_refresh"] is False


def test_update_plex_settings_hides_token(client):
    response = client.patch(
        "/api/settings/plex",
        json={"plex_base_url": "http://plex.local:32400", "plex_token": "secret-token"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["plex_base_url"] == "http://plex.local:32400"
    assert body["has_token"] is True
    assert "plex_token" not in body  # never echoed back


def test_update_plex_settings_partial_update_preserves_other_fields(client):
    client.patch(
        "/api/settings/plex",
        json={"plex_base_url": "http://plex.local:32400", "plex_token": "secret-token"},
    )
    response = client.patch("/api/settings/plex", json={"plex_auto_refresh": True})
    assert response.status_code == 200
    body = response.json()
    assert body["plex_base_url"] == "http://plex.local:32400"
    assert body["has_token"] is True
    assert body["plex_auto_refresh"] is True


def test_plex_test_connection_without_config(client):
    response = client.post("/api/settings/plex/test")
    assert response.status_code == 200
    assert response.json()["ok"] is False


def test_plex_test_connection_success(client, monkeypatch):
    client.patch(
        "/api/settings/plex",
        json={"plex_base_url": "http://plex.local:32400", "plex_token": "tok"},
    )
    monkeypatch.setattr(
        plex_service,
        "test_connection",
        lambda base_url, token: {"ok": True, "server_name": "Fake Server"},
    )
    response = client.post("/api/settings/plex/test")
    assert response.status_code == 200
    assert response.json() == {"ok": True, "server_name": "Fake Server", "error": None}


def test_plex_sections_requires_config(client):
    response = client.get("/api/settings/plex/sections")
    assert response.status_code == 400


def test_plex_sections_success(client, monkeypatch):
    client.patch(
        "/api/settings/plex",
        json={"plex_base_url": "http://plex.local:32400", "plex_token": "tok"},
    )
    monkeypatch.setattr(
        plex_service,
        "list_sections",
        lambda base_url, token: [{"key": "1", "title": "Photos", "type": "photo"}],
    )
    response = client.get("/api/settings/plex/sections")
    assert response.status_code == 200
    assert response.json() == [{"key": "1", "title": "Photos", "type": "photo"}]


def test_plex_refresh_requires_full_config(client):
    response = client.post("/api/settings/plex/refresh")
    assert response.status_code == 400


def test_plex_refresh_success(client, monkeypatch):
    client.patch(
        "/api/settings/plex",
        json={
            "plex_base_url": "http://plex.local:32400",
            "plex_token": "tok",
            "plex_section_id": "2",
        },
    )
    monkeypatch.setattr(plex_service, "refresh_section", lambda base_url, token, section_id: True)
    response = client.post("/api/settings/plex/refresh")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
