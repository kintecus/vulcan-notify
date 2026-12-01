"""Age of a stored freshness stamp.

This module used to subtract a scheduled overnight pause ("quiet hours") from data
age, so the idle loop would not read as an outage. The pause was removed on
2026-12-01, so age is plain wall-clock time again.
"""

from __future__ import annotations

from datetime import datetime


def age_seconds(raw: str | None, now: datetime) -> float | None:
    """Seconds since an ISO stamp, or None if missing or unparseable."""
    if not raw:
        return None
    try:
        stamp = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return (now - stamp).total_seconds()
