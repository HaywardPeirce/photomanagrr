from app.db.session import SessionLocal
from app.models import LibraryRoot
from app.services import library_root_service


def test_reconcile_creates_and_disables_roots(monkeypatch):
    monkeypatch.setenv("LIBRARY_ROOT_SLIDES_CONTAINER_PATH", "/library/slides")
    monkeypatch.setenv("LIBRARY_ROOT_SLIDES_LABEL", "Slides")
    db = SessionLocal()
    try:
        library_root_service.reconcile_library_roots(db)
        root = db.query(LibraryRoot).filter(LibraryRoot.root_key == "SLIDES").first()
        assert root is not None
        assert root.enabled
        assert root.container_path == "/library/slides"
        assert root.label == "Slides"

        monkeypatch.delenv("LIBRARY_ROOT_SLIDES_CONTAINER_PATH")
        monkeypatch.delenv("LIBRARY_ROOT_SLIDES_LABEL")
        library_root_service.reconcile_library_roots(db)
        db.refresh(root)
        assert not root.enabled
    finally:
        db.close()


def test_reconcile_defaults_label_from_key(monkeypatch):
    monkeypatch.setenv("LIBRARY_ROOT_PRINT_SCANS_CONTAINER_PATH", "/library/prints")
    db = SessionLocal()
    try:
        library_root_service.reconcile_library_roots(db)
        root = db.query(LibraryRoot).filter(LibraryRoot.root_key == "PRINT_SCANS").first()
        assert root is not None
        assert root.label == "Print Scans"
    finally:
        db.close()


def test_rename_outlasts_restarts_and_can_be_reset(client, monkeypatch):
    monkeypatch.setenv("LIBRARY_ROOT_NEGS_CONTAINER_PATH", "/library/negs")
    monkeypatch.setenv("LIBRARY_ROOT_NEGS_LABEL", "Negatives")
    db = SessionLocal()
    try:
        library_root_service.reconcile_library_roots(db)
        root_id = db.query(LibraryRoot).filter(LibraryRoot.root_key == "NEGS").one().id
    finally:
        db.close()

    renamed = client.patch(
        f"/api/settings/library-roots/{root_id}", json={"label": "  Grandpa's negatives "}
    ).json()
    assert renamed["label"] == "Grandpa's negatives"
    assert renamed["custom_label"] == "Grandpa's negatives"
    assert renamed["configured_label"] == "Negatives"

    # A restart re-reads .env, but keeps the name given in Settings.
    db = SessionLocal()
    try:
        library_root_service.reconcile_library_roots(db)
        assert db.get(LibraryRoot, root_id).label == "Grandpa's negatives"
    finally:
        db.close()

    assert (
        client.patch(f"/api/settings/library-roots/{root_id}", json={"label": "   "}).status_code
        == 400
    )
    reset = client.patch(f"/api/settings/library-roots/{root_id}", json={"label": None}).json()
    assert reset["label"] == "Negatives"
    assert reset["custom_label"] is None
    listed = next(r for r in client.get("/api/settings/library-roots").json() if r["id"] == root_id)
    assert listed["label"] == "Negatives"
