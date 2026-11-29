import hashlib
import os

from app.config import get_settings


def shard_path(digest: str, ext: str) -> str:
    return os.path.join(digest[:2], digest[2:4], f"{digest}.{ext.lower()}")


def write_derivative(content: bytes, ext: str) -> tuple[str, str]:
    """Writes content-addressed bytes under DERIVATIVES_DIR (sharded by the
    first 4 hex chars of the sha256 of the derivative's own bytes, so tens of
    thousands of derivatives don't pile up in one directory). Identical bytes
    naturally dedupe on disk. Returns (relative_path, sha256_hex)."""
    settings = get_settings()
    digest = hashlib.sha256(content).hexdigest()
    relative_path = shard_path(digest, ext)
    absolute_path = os.path.join(settings.derivatives_dir, relative_path)
    os.makedirs(os.path.dirname(absolute_path), exist_ok=True)
    if not os.path.exists(absolute_path):
        with open(absolute_path, "wb") as f:
            f.write(content)
    return relative_path, digest


def derivative_absolute_path(relative_path: str) -> str:
    settings = get_settings()
    return os.path.join(settings.derivatives_dir, relative_path)
