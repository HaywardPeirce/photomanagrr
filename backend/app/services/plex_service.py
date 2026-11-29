import time

import httpx

from app.logging_setup import get_logger

logger = get_logger(__name__)

_TIMEOUT = 5.0
_RETRY_BACKOFF_SECONDS = 2.0


def _headers(token: str) -> dict:
    return {"X-Plex-Token": token, "Accept": "application/json"}


def _describe(exc: httpx.HTTPError) -> dict:
    """Trimmed fields for logging an httpx failure -- never the whole exception
    or request object, since the request carries the X-Plex-Token header."""
    fields: dict = {"error": type(exc).__name__, "message": str(exc)}
    if isinstance(exc, httpx.HTTPStatusError):
        fields["status"] = exc.response.status_code
        fields["statusText"] = exc.response.reason_phrase
        fields["body"] = exc.response.text[:500]
    try:
        fields["method"] = exc.request.method
        fields["url"] = str(exc.request.url.copy_with(query=None))
    except RuntimeError:  # .request isn't set on every httpx error
        pass
    return fields


def test_connection(base_url: str, token: str) -> dict:
    """GET /identity -- Plex responds 200 with server identity if the token
    is valid. Any failure (network, auth, timeout) is reported back as
    {ok: False, error: ...} rather than raised, since this is a user-facing
    "Test connection" action, not something that should 500."""
    try:
        response = httpx.get(
            f"{base_url.rstrip('/')}/identity", headers=_headers(token), timeout=_TIMEOUT
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        return {"ok": False, "error": str(exc)}

    server_name = None
    try:
        data = response.json()
        server_name = data.get("MediaContainer", {}).get("friendlyName")
    except ValueError:
        pass
    return {"ok": True, "server_name": server_name}


def list_sections(base_url: str, token: str) -> list[dict]:
    response = httpx.get(
        f"{base_url.rstrip('/')}/library/sections", headers=_headers(token), timeout=_TIMEOUT
    )
    response.raise_for_status()
    directories = response.json().get("MediaContainer", {}).get("Directory", [])
    return [
        {"key": d.get("key"), "title": d.get("title"), "type": d.get("type")} for d in directories
    ]


def refresh_section(base_url: str, token: str, section_id: str) -> bool:
    """Fire-and-forget library refresh -- Plex scans asynchronously
    server-side and offers no completion webhook, so we don't wait for it.
    One retry after a short backoff; never raises. A failed refresh does NOT
    mean the export failed -- files landing on disk is the real success
    condition, and Plex's own periodic scan is the fallback safety net."""
    url = f"{base_url.rstrip('/')}/library/sections/{section_id}/refresh"
    for attempt in range(2):
        try:
            response = httpx.get(url, headers=_headers(token), timeout=_TIMEOUT)
            response.raise_for_status()
            return True
        except httpx.HTTPError as exc:
            logger.warning(
                "plex refresh failed", attempt=attempt + 1, sectionId=section_id, **_describe(exc)
            )
            if attempt == 0:
                time.sleep(_RETRY_BACKOFF_SECONDS)
    return False


def record_plex_refresh(db, ok: bool, section_id: str, trigger: str) -> None:
    """Sending a refresh to Plex is an externally visible side effect, so it
    goes in the activity log whichever way it went."""
    from app.services.activity import record_activity

    record_activity(
        db,
        "plex_refresh",
        "Asked Plex to refresh its library" if ok else "Plex didn't accept the library refresh",
        level="info" if ok else "warn",
        data={"ok": ok, "sectionId": section_id, "trigger": trigger},
    )
