"""
Track which IST day already got its blog post.

GitHub Actions schedules are best-effort and can be delayed or dropped, so the
workflow has backup time slots on the same day. last_published.json makes those
extra runs safe: once a post is live for today's IST date, later runs exit
without publishing a duplicate.
"""

import json
import logging
from datetime import datetime, timedelta, timezone

import config

IST = timezone(timedelta(hours=5, minutes=30))


def today_ist() -> str:
    """Today's date in India Standard Time as YYYY-MM-DD."""
    return datetime.now(IST).date().isoformat()


def _load() -> dict:
    """Read last_published.json. A missing or damaged file starts fresh."""
    path = config.LAST_PUBLISHED_FILE
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logging.warning("Could not read %s: %s", path.name, exc)
        return {}
    return data if isinstance(data, dict) else {}


def is_marked_today() -> bool:
    """True when last_published.json already records today's IST date."""
    return _load().get("last_published_date") == today_ist()


def mark_published_today() -> None:
    """Save today's IST date after a successful public publish."""
    data = _load()
    data["last_published_date"] = today_ist()

    path = config.LAST_PUBLISHED_FILE
    temp_path = path.with_suffix(".tmp")
    temp_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(path)
    logging.info("Recorded today's publish date (%s IST).", data["last_published_date"])
