import httpx
import pytest

from app.services import plex_service


class _FakeResponse:
    def __init__(self, status_code=200, json_data=None):
        self.status_code = status_code
        self._json_data = json_data or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=self)

    def json(self):
        return self._json_data


def test_test_connection_success(monkeypatch):
    def fake_get(url, headers=None, timeout=None):
        assert url == "http://plex.local:32400/identity"
        assert headers["X-Plex-Token"] == "tok"
        return _FakeResponse(200, {"MediaContainer": {"friendlyName": "My Plex Server"}})

    monkeypatch.setattr(plex_service.httpx, "get", fake_get)
    result = plex_service.test_connection("http://plex.local:32400", "tok")
    assert result == {"ok": True, "server_name": "My Plex Server"}


def test_test_connection_strips_trailing_slash(monkeypatch):
    captured = {}

    def fake_get(url, headers=None, timeout=None):
        captured["url"] = url
        return _FakeResponse(200, {"MediaContainer": {}})

    monkeypatch.setattr(plex_service.httpx, "get", fake_get)
    plex_service.test_connection("http://plex.local:32400/", "tok")
    assert captured["url"] == "http://plex.local:32400/identity"


def test_test_connection_failure_returns_error_not_raise(monkeypatch):
    def fake_get(url, headers=None, timeout=None):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(plex_service.httpx, "get", fake_get)
    result = plex_service.test_connection("http://plex.local:32400", "bad-token")
    assert result["ok"] is False
    assert "connection refused" in result["error"]


def test_test_connection_bad_auth_returns_error(monkeypatch):
    def fake_get(url, headers=None, timeout=None):
        return _FakeResponse(401)

    monkeypatch.setattr(plex_service.httpx, "get", fake_get)
    result = plex_service.test_connection("http://plex.local:32400", "bad-token")
    assert result["ok"] is False


def test_list_sections_parses_directories(monkeypatch):
    def fake_get(url, headers=None, timeout=None):
        assert url == "http://plex.local:32400/library/sections"
        return _FakeResponse(
            200,
            {
                "MediaContainer": {
                    "Directory": [
                        {"key": "1", "title": "Movies", "type": "movie"},
                        {"key": "2", "title": "Photos", "type": "photo"},
                    ]
                }
            },
        )

    monkeypatch.setattr(plex_service.httpx, "get", fake_get)
    sections = plex_service.list_sections("http://plex.local:32400", "tok")
    assert sections == [
        {"key": "1", "title": "Movies", "type": "movie"},
        {"key": "2", "title": "Photos", "type": "photo"},
    ]


def test_refresh_section_success_no_retry(monkeypatch):
    call_count = {"n": 0}

    def fake_get(url, headers=None, timeout=None):
        call_count["n"] += 1
        assert url == "http://plex.local:32400/library/sections/2/refresh"
        return _FakeResponse(200)

    monkeypatch.setattr(plex_service.httpx, "get", fake_get)
    ok = plex_service.refresh_section("http://plex.local:32400", "tok", "2")
    assert ok is True
    assert call_count["n"] == 1


def test_refresh_section_retries_once_then_succeeds(monkeypatch):
    call_count = {"n": 0}

    def fake_get(url, headers=None, timeout=None):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise httpx.ConnectError("temporary failure")
        return _FakeResponse(200)

    monkeypatch.setattr(plex_service.httpx, "get", fake_get)
    monkeypatch.setattr(plex_service.time, "sleep", lambda _seconds: None)
    ok = plex_service.refresh_section("http://plex.local:32400", "tok", "2")
    assert ok is True
    assert call_count["n"] == 2


def test_refresh_section_fails_after_retry_never_raises(monkeypatch):
    def fake_get(url, headers=None, timeout=None):
        raise httpx.ConnectError("always fails")

    monkeypatch.setattr(plex_service.httpx, "get", fake_get)
    monkeypatch.setattr(plex_service.time, "sleep", lambda _seconds: None)
    ok = plex_service.refresh_section("http://plex.local:32400", "tok", "2")
    assert ok is False


@pytest.mark.parametrize("status", [401, 404, 500])
def test_list_sections_raises_on_http_error(monkeypatch, status):
    def fake_get(url, headers=None, timeout=None):
        return _FakeResponse(status)

    monkeypatch.setattr(plex_service.httpx, "get", fake_get)
    with pytest.raises(httpx.HTTPStatusError):
        plex_service.list_sections("http://plex.local:32400", "tok")
