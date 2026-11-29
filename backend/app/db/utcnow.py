from datetime import UTC, datetime


def utcnow() -> datetime:
    """Naive UTC datetime -- the app's one timestamp convention throughout
    (DB columns, EXIF-derived dates, job timestamps), since SQLite has no
    native datetime type and mixing naive/aware strings in the same column
    breaks lexicographic ordering. Never compare against tz-aware datetimes."""
    return datetime.now(UTC).replace(tzinfo=None)
