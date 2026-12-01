from sqlalchemy.orm import Session as DBSession

from app.config import get_settings
from app.models import LibraryRoot


def reconcile_library_roots(db: DBSession) -> None:
    """Library roots are declared via LIBRARY_ROOT_<KEY>_CONTAINER_PATH env vars
    (see app.config.Settings.library_roots) -- this mirrors them into the DB so
    Settings > Library has something to list/label/scan. A root whose env var
    disappears is disabled, never deleted, so its photos/derivatives/tags/albums
    stay intact (matches the "originals never touched, nothing silently lost"
    principle even for configuration, not just files)."""
    settings = get_settings()
    configured_keys: set[str] = set()

    for root_config in settings.library_roots:
        configured_keys.add(root_config.key)
        existing = db.query(LibraryRoot).filter(LibraryRoot.root_key == root_config.key).first()
        if existing is None:
            db.add(
                LibraryRoot(
                    root_key=root_config.key,
                    label=root_config.label,
                    container_path=root_config.container_path,
                    enabled=True,
                )
            )
        else:
            # A name given in Settings outlasts restarts; .env's is the default.
            existing.label = existing.custom_label or root_config.label
            existing.container_path = root_config.container_path
            existing.enabled = True

    for root in db.query(LibraryRoot).all():
        if root.root_key not in configured_keys and root.enabled:
            root.enabled = False

    db.commit()


def configured_label(root: LibraryRoot) -> str:
    """The root's name from .env (LIBRARY_ROOT_<KEY>_LABEL), or the default
    made from its key when that's unset or the root is no longer configured."""
    for root_config in get_settings().library_roots:
        if root_config.key == root.root_key:
            return root_config.label
    return root.root_key.replace("_", " ").title()


def rename(db: DBSession, root: LibraryRoot, label: str | None) -> None:
    """Gives the root a custom name, or with None (or the .env name) goes
    back to the one from .env."""
    default = configured_label(root)
    label = label.strip() if label else None
    root.custom_label = label if label and label != default else None
    root.label = root.custom_label or default
    db.commit()
