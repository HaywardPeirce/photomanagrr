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
