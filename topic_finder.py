"""
Find one fresh blog topic for the day.

The niche is AI tools, technology news and student career tips for an Indian
audience. The flow is:

1. Read Google Trends daily RSS for India (geo=IN) and Google News RSS for
   India (English and Hindi). These need no API key.
2. Keep only headlines that contain a word from config.NICHE_KEYWORDS.
3. If nothing matches, make at most two Google News RSS searches using
   config.FALLBACK_SEARCH_QUERIES. If GOOGLE_API_KEY and GOOGLE_CX are set,
   the second search uses Google Custom Search instead.
4. If all searches fail, ask Groq for a fresh topic idea.

used_topics.json remembers old topics so they are never repeated.
"""

import html
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache

import requests

import config

GOOGLE_TRENDS_RSS = "https://trends.google.com/trending/rss"
GOOGLE_NEWS_RSS = "https://news.google.com/rss"
GOOGLE_NEWS_SEARCH = "https://news.google.com/rss/search"
GOOGLE_CSE_API = "https://www.googleapis.com/customsearch/v1"
USER_AGENT = "BloggerAgent/1.0"

# No API key is needed for these three feeds.
NEWS_FEEDS = [
    {
        "name": "Google Trends India",
        "url": GOOGLE_TRENDS_RSS,
        "params": {"geo": config.TRENDING_GEO},
    },
    {
        "name": "Google News India (English)",
        "url": GOOGLE_NEWS_RSS,
        "params": {"hl": "en-IN", "gl": "IN", "ceid": "IN:en"},
    },
    {
        "name": "Google News India (Hindi)",
        "url": GOOGLE_NEWS_RSS,
        "params": {"hl": "hi-IN", "gl": "IN", "ceid": "IN:hi"},
    },
]


# ---------------------------------------------------------------------------
# Topic history
# ---------------------------------------------------------------------------

def _normalize(topic: str) -> str:
    """Text used only for duplicate checks."""
    text = str(topic or "").lower()
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"[^\w\s'-]", "", text, flags=re.UNICODE)
    return text


def load_used_topics() -> list[str]:
    """Read used_topics.json and create it with [] when missing."""
    path = config.USED_TOPICS_FILE
    if not path.exists():
        _write_topics([])
        return []

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logging.error("Could not read %s: %s", path.name, exc)
        backup = path.with_name("used_topics.corrupt.json")
        try:
            path.replace(backup)
            logging.warning("Moved the damaged file to %s", backup.name)
        except OSError:
            pass
        return []

    if isinstance(data, list):
        return [str(item).strip() for item in data if str(item).strip()]
    if isinstance(data, dict) and isinstance(data.get("topics"), list):
        return [str(item).strip() for item in data["topics"] if str(item).strip()]

    logging.warning("%s does not contain a list. Starting fresh.", path.name)
    return []


def _write_topics(topics: list[str]) -> None:
    """Save the topic list safely: write a temp file, then replace."""
    path = config.USED_TOPICS_FILE
    temp_path = path.with_suffix(".tmp")
    temp_path.write_text(
        json.dumps(topics, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temp_path.replace(path)


def save_used_topic(topic: str) -> None:
    """Remember a topic after a successful publish or draft."""
    topic = str(topic or "").strip()
    if not topic:
        return

    topics = load_used_topics()
    normalized = {_normalize(item) for item in topics}
    if _normalize(topic) in normalized:
        logging.info("Topic is already in used_topics.json: %s", topic)
        return

    topics.append(topic)
    _write_topics(topics)
    logging.info("Saved topic to used_topics.json: %s", topic)


# ---------------------------------------------------------------------------
# Network and RSS helpers
# ---------------------------------------------------------------------------

def _get(url: str, params: dict | None = None) -> requests.Response:
    """GET with retries for network errors and temporary server errors."""
    last_error = None
    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            response = requests.get(
                url,
                params=params,
                headers={"User-Agent": USER_AGENT},
                timeout=config.REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            status = exc.response.status_code if exc.response is not None else None
            last_error = exc

            # Do not retry normal client errors such as 400 or 404.
            if status is not None and status != 429 and status < 500:
                raise

            if attempt == config.MAX_RETRIES:
                break
            wait = config.RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
            logging.warning(
                "Search request failed (%s). Retry %d/%d in %.1fs...",
                exc,
                attempt + 1,
                config.MAX_RETRIES,
                wait,
            )
            time.sleep(wait)

    raise RuntimeError(
        f"Search request failed after {config.MAX_RETRIES} attempts: {last_error}"
    )


def _clean_headline(value: str) -> str:
    """Tidy a news or trends title."""
    text = html.unescape(value or "")
    text = re.sub(r"\s+", " ", text).strip()
    # Google News adds " - Publisher" at the end of each headline.
    text = re.sub(r"\s+-\s+[^-]{2,40}$", "", text).strip()
    return text.strip(" \"'|")


def _parse_pubdate(value: str | None) -> datetime | None:
    """Convert an RSS pubDate string into a timezone-aware datetime."""
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(str(value).strip())
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _items_from_rss(content: bytes) -> list[dict]:
    """Read RSS XML and return a list of {"title": ..., "published": ...}."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise RuntimeError(f"Invalid RSS XML: {exc}") from exc

    items = []
    for node in root.iter():
        if node.tag.split("}")[-1] != "item":
            continue

        title_text = ""
        published = None
        for child in node:
            tag = child.tag.split("}")[-1]
            if tag == "title" and not title_text:
                title_text = child.text or ""
            elif tag == "pubDate":
                published = _parse_pubdate(child.text)

        title = _clean_headline(title_text)
        if title:
            items.append({"title": title, "published": published})

    return items


def _fetch_feed(name: str, url: str, params: dict) -> list[dict]:
    """Download one RSS feed. A failed feed should not stop the run."""
    logging.info("Reading %s...", name)
    try:
        response = _get(url, params=params)
        items = _items_from_rss(response.content)
    except Exception as exc:  # noqa: BLE001 - try the next feed
        logging.warning("%s failed: %s", name, exc)
        return []

    logging.info("%s returned %d headline(s).", name, len(items))
    return items


# ---------------------------------------------------------------------------
# Niche matching
# ---------------------------------------------------------------------------

def _keyword_pattern(keyword: str) -> re.Pattern | None:
    """Build a case-insensitive pattern for one niche keyword."""
    keyword = str(keyword or "").strip()
    if not keyword:
        return None

    escaped = re.escape(keyword)
    if re.search(r"[A-Za-z]", keyword):
        # Short English words like "AI" or "app" must match as whole words,
        # so headlines such as "said" or "apple" are not false matches.
        return re.compile(
            rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])",
            re.IGNORECASE,
        )
    # Hindi (Devanagari) phrases can match as normal substrings.
    return re.compile(escaped, re.IGNORECASE)


@lru_cache(maxsize=1)
def _niche_patterns() -> tuple[re.Pattern, ...]:
    """Compile config.NICHE_KEYWORDS once per run."""
    patterns = []
    for keyword in config.NICHE_KEYWORDS:
        pattern = _keyword_pattern(keyword)
        if pattern is not None:
            patterns.append(pattern)
    return tuple(patterns)


def _matches_niche(title: str) -> bool:
    return any(pattern.search(title) for pattern in _niche_patterns())


def _keyword_hits(title: str) -> int:
    return sum(1 for pattern in _niche_patterns() if pattern.search(title))


def _filter_niche(items: list[dict]) -> list[dict]:
    return [item for item in items if _matches_niche(item["title"])]


def _sort_by_hits(items: list[dict]) -> list[dict]:
    """Headlines with more niche keywords come first (stable sort)."""
    return sorted(items, key=lambda item: _keyword_hits(item["title"]), reverse=True)


def _sort_fresh_first(items: list[dict]) -> list[dict]:
    """Newest headlines first. Headlines without a date keep their order."""
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(
        items,
        key=lambda item: item.get("published") or oldest,
        reverse=True,
    )


# ---------------------------------------------------------------------------
# Topic sources
# ---------------------------------------------------------------------------

def _trending_items() -> list[dict]:
    """Collect Google Trends + Google News India headlines, filtered by niche."""
    items = []
    for feed in NEWS_FEEDS:
        items.extend(_fetch_feed(feed["name"], feed["url"], feed["params"]))

    matched = _filter_niche(items)
    logging.info(
        "%d of %d trending headline(s) matched the niche keywords.",
        len(matched),
        len(items),
    )
    return _sort_by_hits(matched)


def _google_news_search(query: str) -> list[dict]:
    """Search Google News RSS for India (English). No API key needed."""
    response = _get(
        GOOGLE_NEWS_SEARCH,
        params={
            "q": query,
            "hl": "en-IN",
            "gl": "IN",
            "ceid": "IN:en",
        },
    )
    return _items_from_rss(response.content)


def _custom_search_items(query: str) -> list[dict]:
    """Optional fallback using the Google Custom Search JSON API."""
    response = _get(
        GOOGLE_CSE_API,
        params={
            "key": config.GOOGLE_API_KEY,
            "cx": config.GOOGLE_CX,
            "q": query,
            "num": 10,
        },
    )
    data = response.json()
    items = []
    for entry in data.get("items", []):
        title = _clean_headline(entry.get("title", ""))
        if title:
            items.append({"title": title, "published": None})
    return items


def _pick_fresh(items: list[dict], used: set[str], freshest: bool = False) -> str | None:
    """Return the first unused, usable headline."""
    if freshest:
        items = _sort_fresh_first(items)

    for item in items:
        candidate = _clean_headline(item["title"])
        if len(candidate) < 8 or len(candidate) > 140:
            continue
        if _normalize(candidate) in used:
            continue
        return candidate
    return None


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def find_topic() -> str:
    """Find a fresh topic, using at most two searches before the Groq fallback."""
    used_topics = load_used_topics()
    used = {_normalize(topic) for topic in used_topics}
    logging.info("Loaded %d used topic(s).", len(used_topics))

    # Step 1: free trending feeds (no API key, no search quota).
    logging.info("Step 1: checking today's trending feeds for India...")
    try:
        trending = _trending_items()
    except Exception as exc:  # noqa: BLE001 - fall through to search
        trending = []
        logging.warning("Trending feeds failed: %s", exc)

    topic = _pick_fresh(trending, used)
    if topic:
        logging.info("Selected topic from trending feeds: %s", topic)
        return topic

    if not trending:
        logging.info("No fresh trending topic matched the niche keywords.")

    # Step 2: at most two searches.
    queries = config.FALLBACK_SEARCH_QUERIES[: config.MAX_TOPIC_SEARCHES]
    for index, query in enumerate(queries, start=1):
        try:
            if index == 2 and config.GOOGLE_API_KEY and config.GOOGLE_CX:
                logging.info(
                    'Search %d/%d: Google Custom Search for "%s"...',
                    index,
                    len(queries),
                    query,
                )
                items = _custom_search_items(query)
            else:
                logging.info(
                    'Search %d/%d: Google News RSS search for "%s"...',
                    index,
                    len(queries),
                    query,
                )
                items = _google_news_search(query)
        except Exception as exc:  # noqa: BLE001 - try the next search
            logging.warning("Search %d failed: %s", index, exc)
            continue

        # Search results should already be niche-related. Prefer headlines
        # that contain a keyword, then pick the freshest unused one.
        matched = _filter_niche(items)
        topic = _pick_fresh(matched, used, freshest=True)
        if not topic:
            topic = _pick_fresh(items, used, freshest=True)
        if topic:
            logging.info("Selected topic from search %d: %s", index, topic)
            return topic

    # Step 3: AI fallback.
    logging.info("No fresh search topic found. Asking Groq for an idea...")
    from blog_writer import generate_topic_idea

    topic = generate_topic_idea(config.NICHE, used_topics)
    logging.info("Groq suggested topic: %s", topic)
    return topic
