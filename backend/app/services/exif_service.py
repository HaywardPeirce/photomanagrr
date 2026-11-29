import json
import subprocess
from datetime import datetime

from app.config import get_settings


def read_exif(path: str) -> dict:
    """Shell out to exiftool for metadata. Returns {} on any failure (missing
    binary, corrupt file, timeout) rather than raising -- a photo with
    unreadable EXIF should still get scanned, just with fewer fields filled in."""
    settings = get_settings()
    try:
        result = subprocess.run(
            [settings.exiftool_path, "-json", "-n", path],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return {}
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {}
    return data[0] if data else {}


def parse_capture_date(exif: dict) -> datetime | None:
    for key in ("DateTimeOriginal", "CreateDate", "ModifyDate"):
        value = exif.get(key)
        if not value:
            continue
        try:
            return datetime.strptime(str(value), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            continue
    return None


def parse_dimensions(exif: dict) -> tuple[int | None, int | None]:
    width = exif.get("ImageWidth")
    height = exif.get("ImageHeight")
    return (
        int(width) if isinstance(width, int | float) else None,
        int(height) if isinstance(height, int | float) else None,
    )


def parse_bit_depth(exif: dict) -> int | None:
    bits = exif.get("BitsPerSample")
    if bits is None:
        return None
    if isinstance(bits, str):
        parts = bits.split()
        return int(parts[0]) if parts else None
    if isinstance(bits, list):
        return int(bits[0]) if bits else None
    if isinstance(bits, int | float):
        return int(bits)
    return None
