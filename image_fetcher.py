"""
Find one relevant landscape image on Pixabay.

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
USER_AGENT = "BloggerAgent/1.0"


def _get(params: dict) -> requests.Response:
    last_error = None
    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            response = requests.get(
                PIXABAY_URL,
                params=params,
                headers={"User-Agent": USER_AGENT},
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
                "Pixabay request failed (%s). Retry %d/%d in %.1fs...",
                exc,
                attempt + 1,
                config.MAX_RETRIES,
                wait,
            )
            time.sleep(wait)
    raise RuntimeError(f"Pixabay request failed: {last_error}")


def _alt_text(tags: str, keyword: str) -> str:
    text = re.sub(r"\s+", " ", str(tags or "")).strip(" ,")
    if len(text) > 120:
        text = text[:117].rsplit(" ", 1)[0] + "..."
    return text or f"{keyword} image"


def fetch_image(keyword: str) -> dict | None:
    """Return image information, or None when no image is available."""
    keyword = str(keyword or "").strip()
    if not keyword:
        logging.warning("No image keyword was provided. Skipping image.")
        return None

    if not config.PIXABAY_API_KEY:
        logging.warning("PIXABAY_API_KEY is missing. Publishing without an image.")
        return None

    try:
        response = _get(
            {
                "key": config.PIXABAY_API_KEY,
                "q": keyword[:100],
                "image_type": "photo",
                "orientation": "horizontal",
                "safesearch": "true",
                "per_page": 5,
                "page": 1,
            }
        )
        data = response.json()
    except Exception as exc:  # noqa: BLE001 - image is optional
        logging.warning("Could not fetch a Pixabay image: %s", exc)
        return None

    hits = data.get("hits") if isinstance(data, dict) else None
    if not isinstance(hits, list):
        logging.warning("Pixabay returned an unexpected response. Continuing without image.")
        return None

    for hit in hits:
        url = (
            hit.get("largeImageURL")
            or hit.get("webformatURL")
            or hit.get("previewURL")
            or ""
        )
        if not str(url).startswith("https://"):
            continue

        return {
            "url": url,
            "page_url": hit.get("pageURL") or "",
            "alt": _alt_text(hit.get("tags", ""), keyword),
        }

    logging.info("No suitable Pixabay image found for %r. Continuing without image.", keyword)
    return None


def build_image_html(image: dict | None) -> str:
    """Create the figure that goes at the top of the blog body."""
    if not image:
        return ""

    src = html.escape(str(image.get("url", "")), quote=True)
    alt = html.escape(str(image.get("alt", "")), quote=True)
    page_url = html.escape(str(image.get("page_url", "")), quote=True)

    if page_url:
        credit = (
            f'Image from <a href="{page_url}" target="_blank" '
            'rel="noopener noreferrer">Pixabay</a>'
        )
    else:
        credit = "Image from Pixabay"

    return (
        '<figure class="blog-image">\n'
        f'  <img src="{src}" alt="{alt}" loading="lazy">\n'
        f"  <figcaption>{credit}</figcaption>\n"
        "</figure>"
    )
