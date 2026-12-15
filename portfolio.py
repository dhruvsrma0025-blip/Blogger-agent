"""
Add the portfolio link to every alternate blog post.

portfolio_state.json remembers whether the *next* published post should
include the link. The state is flipped only after Blogger accepts a post, so
a failed publish never breaks the yes/no/yes/no pattern.
"""

import html
import json
import logging

import config


def _default_state() -> dict:
    return {"include_in_next_post": True}


def load_state() -> dict:
    """Read the state file. A missing or damaged file starts a new cycle."""
    path = config.PORTFOLIO_STATE_FILE
    if not path.exists():
        return _default_state()

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logging.warning("Could not read %s: %s. Using the default.", path.name, exc)
        return _default_state()

    if not isinstance(data, dict) or not isinstance(data.get("include_in_next_post"), bool):
        logging.warning("%s is not valid. Using the default.", path.name)
        return _default_state()
    return data


def should_include() -> bool:
    """True when this post should contain the portfolio link."""
    return bool(config.PORTFOLIO_URL) and load_state()["include_in_next_post"]


def mark_published() -> None:
    """Flip the state after a successful publish."""
    if not config.PORTFOLIO_URL:
        return

    state = load_state()
    state["include_in_next_post"] = not state["include_in_next_post"]

    path = config.PORTFOLIO_STATE_FILE
    temp_path = path.with_suffix(".tmp")
    temp_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(path)
    logging.info(
        "Portfolio link %s for the next post.",
        "enabled" if state["include_in_next_post"] else "disabled",
    )


def build_html() -> str:
    """Build the small Hinglish footer that links to the portfolio."""
    url = html.escape(config.PORTFOLIO_URL, quote=True)
    return (
        "<p><strong>Mera Portfolio:</strong> Mere aur bhi projects aur kaam "
        f'dekhne ke liye <a href="{url}" target="_blank" rel="noopener noreferrer">'
        "yahan click karein</a>.</p>"
    )
