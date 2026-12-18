"""
Find one relevant landscape image for a blog post.

Pixabay's API returns short-lived signed links (pixabay.com/get/...) that stop
working after a while, which leaves broken images on Blogger. This module
always uses permanent CDN links instead: cdn.pixabay.com for Pixabay and
images.unsplash.com for Unsplash (used as a fallback when a key is set).

Only the image link is used. No image data is downloaded or stored.
If no image is found, the post continues without an image.
"""

import html
import logging
import re
import time

import requests

import config

PIXABAY_URL = "https://pixabay.com/api/"
UNSPLASH_URL = "https://api.unsplash.com/search/photos"
USER_AGENT = "BloggerAgent/1.0"

# Larger sizes tried in order on cdn.pixabay.com. The API's previewURL is the
# permanent _150.jpg link; swapping the suffix gives a full-size image.
PIXABAY_SIZES = ("_1280", "_960_720", "_640")

FIGURE_STYLE = "margin:0 0 20px;text-align:center;"
IMG_STYLE = (
    "display:block;max-width:100%;height:auto;margin:0 auto;border-radius:10px;"
)
CAPTION_STYLE = "margin-top:6px;font-size:12px;color:#666;"


def _get(url: str, params: dict, headers: dict | None = None) -> requests.Response:
    last_error = None
    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            response = requests.get(
                url,
                params=params,
                headers={"User-Agent": USER_AGENT, **(headers or {})},
                timeout=config.REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            status = exc.response.status_code if exc.response is not None else None
            last_error = exc
            if status is not None and status != 429 and status < 500:
                raise
            if attempt == config.MAX_RETRIES:
                break
            wait = config.RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
            logging.warning(
                "Image search failed (%s). Retry %d/%d in %.1fs...",
                exc,
                attempt + 1,
                config.MAX_RETRIES,
                wait,
            )
            time.sleep(wait)
    raise RuntimeError(f"Image search failed: {last_error}")


def _url_is_image(url: str) -> bool:
    """Return True only when the URL really loads as an image."""
    try:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=config.REQUEST_TIMEOUT,
            stream=True,
        )
        try:
            content_type = response.headers.get("Content-Type", "").lower()
            return response.status_code == 200 and content_type.startswith("image/")
        finally:
            response.close()
    except requests.RequestException:
        return False


def _alt_text(text: str, keyword: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip(" ,")
    if len(text) > 120:
        text = text[:117].rsplit(" ", 1)[0] + "..."
    return text or f"{keyword} image"


def _pixabay_cdn_url(hit: dict) -> str:
    """Turn a Pixabay hit into a permanent cdn.pixabay.com image URL."""
    preview = str(hit.get("previewURL") or "").strip()
    if not preview.startswith("https://cdn.pixabay.com/"):
        return ""

    match = re.search(r"_[0-9]+(?=\.[A-Za-z]+$)", preview)
    if match:
        base = preview[: match.start()]
        extension = preview[match.end():]
        for size in PIXABAY_SIZES:
            candidate = f"{base}{size}{extension}"
            if _url_is_image(candidate):
                return candidate

    # The 150px preview itself is permanent, so it is better than a dead link.
    if _url_is_image(preview):
        return preview
    return ""


def _fetch_pixabay(keyword: str) -> dict | None:
    if not config.PIXABAY_API_KEY:
        logging.warning("PIXABAY_API_KEY is missing. Trying next image source.")
        return None

    try:
        response = _get(
            PIXABAY_URL,
            {
                "key": config.PIXABAY_API_KEY,
                "q": keyword[:100],
                "image_type": "photo",
                "orientation": "horizontal",
                "safesearch": "true",
                "per_page": 5,
                "page": 1,
            },
        )
        data = response.json()
    except Exception as exc:  # noqa: BLE001 - image is optional
        logging.warning("Could not fetch a Pixabay image: %s", exc)
        return None

    hits = data.get("hits") if isinstance(data, dict) else None
    if not isinstance(hits, list):
        logging.warning("Pixabay returned an unexpected response. Trying next image source.")
        return None

    for hit in hits:
        # Never use largeImageURL/webformatURL here: they are signed
        # pixabay.com/get/ links that expire and show up broken on Blogger.
        url = _pixabay_cdn_url(hit)
        if not url:
            continue

        return {
            "url": url,
            "page_url": hit.get("pageURL") or "",
            "alt": _alt_text(hit.get("tags", ""), keyword),
            "source": "pixabay",
        }

    logging.info("No suitable Pixabay image found for %r.", keyword)
    return None


def _fetch_unsplash(keyword: str) -> dict | None:
    if not config.UNSPLASH_ACCESS_KEY:
        return None

    try:
        response = _get(
            UNSPLASH_URL,
            {
                "query": keyword[:100],
                "per_page": 5,
                "orientation": "landscape",
            },
            headers={
                "Authorization": f"Client-ID {config.UNSPLASH_ACCESS_KEY}",
                "Accept-Version": "v1",
            },
        )
        data = response.json()
    except Exception as exc:  # noqa: BLE001 - image is optional
        logging.warning("Could not fetch an Unsplash image: %s", exc)
        return None

    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        return None

    for item in results:
        urls = item.get("urls") or {}
        url = urls.get("regular") or urls.get("small") or ""
        if not str(url).startswith("https://images.unsplash.com/"):
            continue

        user = item.get("user") or {}
        name = str(user.get("name") or "").strip()
        username = str(user.get("username") or "").strip()
        page_url = (
            f"https://unsplash.com/@{username}?utm_source=blogger_agent&utm_medium=referral"
            if username
            else "https://unsplash.com/?utm_source=blogger_agent&utm_medium=referral"
        )
        return {
            "url": url,
            "page_url": page_url,
            "alt": _alt_text(
                item.get("alt_description") or item.get("description") or "",
                keyword,
            ),
            "source": "unsplash",
            "author": name,
        }

    logging.info("No suitable Unsplash image found for %r.", keyword)
    return None


def fetch_image(keyword: str) -> dict | None:
    """Return image information, or None when no image is available."""
    keyword = str(keyword or "").strip()
    if not keyword:
        logging.warning("No image keyword was provided. Skipping image.")
        return None

    image = _fetch_pixabay(keyword)
    if image:
        return image

    image = _fetch_unsplash(keyword)
    if image:
        return image

    logging.info("No image found for %r. Continuing without image.", keyword)
    return None


def build_image_html(image: dict | None) -> str:
    """Create the figure that goes at the top of the blog body."""
    if not image:
        return ""

    src = html.escape(str(image.get("url", "")), quote=True)
    alt = html.escape(str(image.get("alt", "")), quote=True)
    page_url = html.escape(str(image.get("page_url", "")), quote=True)

    if image.get("source") == "unsplash":
        author = html.escape(str(image.get("author") or "Photographer"), quote=True)
        credit = (
            f'Photo by <a href="{page_url}" target="_blank" '
            f'rel="noopener noreferrer">{author}</a> on '
            '<a href="https://unsplash.com/?utm_source=blogger_agent&utm_medium=referral" '
            'target="_blank" rel="noopener noreferrer">Unsplash</a>'
        )
    elif page_url:
        credit = (
            f'Image from <a href="{page_url}" target="_blank" '
            'rel="noopener noreferrer">Pixabay</a>'
        )
    else:
        credit = "Image from Pixabay"

    return (
        f'<figure class="blog-image" style="{FIGURE_STYLE}">\n'
        f'  <img src="{src}" alt="{alt}" loading="lazy" style="{IMG_STYLE}">\n'
        f'  <figcaption style="{CAPTION_STYLE}">{credit}</figcaption>\n'
        "</figure>"
    )
