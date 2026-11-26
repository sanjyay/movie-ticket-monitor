from datetime import UTC
from email.utils import parsedate_to_datetime


def retry_deadline(header: str | None, now: float) -> float:
    if not header:
        return now
    try:
        if header.isascii() and header.isdecimal():
            # Larger valid values are effectively indefinite without overflowing storage.
            return now + (int(header) if len(header) <= 15 else 1e15)
        value = parsedate_to_datetime(header)
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return max(now, value.timestamp())
    except (ValueError, OverflowError, TypeError):
        return now
