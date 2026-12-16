"""
Blogger Agent entry point.

Examples:
    python main.py --dry-run
    python main.py --auth-only
    python main.py --draft
    python main.py
"""

import argparse
import html
import logging
import sys
import warnings
from datetime import datetime

# Some locked-down Windows machines block the optional charset detector DLLs.
# This project only handles UTF-8 text, so requests can safely continue without them.
warnings.filterwarnings(
    "ignore",
    message="Unable to find acceptable character detection dependency",
)

import blog_writer
import blogger_publisher
import config
import image_fetcher
import portfolio
import publish_state
import topic_finder


def setup_logging() -> None:
    """Show clear logs with a timestamp on every line."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find a topic, write a blog post with Groq, and publish it to Blogger."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate and save the HTML only. Do not publish.",
    )
    parser.add_argument(
        "--draft",
        action="store_true",
        help="Publish to Blogger as a draft instead of a public post.",
    )
    parser.add_argument(
        "--auth-only",
        action="store_true",
        help="Only refresh the Google login token and exit. No post is created.",
    )
    return parser.parse_args()


def build_preview_html(post: dict, body_html: str) -> str:
    """Build a complete HTML page so the output/ file can be opened in a browser."""
    title = html.escape(post["title"])
    description = html.escape(post.get("meta_description", ""))
    return f"""<!DOCTYPE html>
<html lang="en-IN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <meta name="description" content="{description}">
</head>
<body>
  <article>
    <h1>{title}</h1>
    {body_html}
  </article>
</body>
</html>
"""


def save_preview(post: dict, body_html: str) -> str:
    """Save the generated post in output/ and return the file path."""
    config.ensure_output_dir()
    day = datetime.now().strftime("%Y-%m-%d")
    filename = f"{day}-{post['slug']}.html"
    path = config.OUTPUT_DIR / filename
    path.write_text(build_preview_html(post, body_html), encoding="utf-8")
    return str(path)


def already_published_today() -> bool:
    """Keep backup scheduled runs from publishing a second post on the same day."""
    if publish_state.is_marked_today():
        return True

    # The state file can be missing or stale (for example a previous run
    # published the post but failed before saving state). Ask Blogger directly.
    if blogger_publisher.has_live_post_today_ist():
        publish_state.mark_published_today()
        return True
    return False


def run(args: argparse.Namespace) -> None:
    config.validate(require_blogger=not args.dry_run)

    if args.auth_only:
        logging.info("Refreshing the Google login token...")
        blogger_publisher.get_access_token()
        logging.info("Google OAuth token is ready. No post was created.")
        return

    if not args.dry_run and not args.draft and already_published_today():
        logging.info(
            "Today's blog is already live (%s IST). Skipping duplicate run.",
            publish_state.today_ist(),
        )
        return

    config.ensure_output_dir()

    logging.info(
        "Starting Blogger Agent | dry_run=%s | draft=%s",
        args.dry_run,
        args.draft,
    )
    logging.info("Niche: %s", config.NICHE)

    logging.info("Looking for a fresh topic...")
    topic = topic_finder.find_topic()
    logging.info("Selected topic: %s", topic)

    logging.info("Writing the blog post with model: %s", config.GROQ_MODEL)
    post = blog_writer.write_blog(topic)
    logging.info("Generated title: %s", post["title"])

    logging.info("Finding a Pixabay image for: %s", post["image_keyword"])
    image = image_fetcher.fetch_image(post["image_keyword"])
    image_html = image_fetcher.build_image_html(image) if image else ""
    body_html = (image_html + "\n" + post["html"]).strip()

    # The portfolio link goes into every alternate post.
    if portfolio.should_include():
        body_html = (body_html + "\n" + portfolio.build_html()).strip()
        logging.info("Portfolio link included in this post.")
    else:
        logging.info("Portfolio link skipped for this post.")

    preview_path = save_preview(post, body_html)
    logging.info("Saved HTML preview: %s", preview_path)

    if args.dry_run:
        logging.info("Dry run finished. Nothing was published and the topic was not saved.")
        return

    logging.info("Sending the post to Blogger...")
    post_url = blogger_publisher.publish_post(
        title=post["title"],
        html=body_html,
        labels=post["labels"],
        draft=args.draft,
    )

    # Mark the day right away so no later scheduled run publishes a duplicate.
    if not args.draft:
        publish_state.mark_published_today()

    # Only save the topic after Blogger accepted the post or draft.
    topic_finder.save_used_topic(topic)
    portfolio.mark_published()

    if post_url:
        print(f"Post URL: {post_url}")
    else:
        print("Post published, but Blogger did not return a URL.")


def main() -> int:
    setup_logging()
    args = parse_args()
    try:
        run(args)
    except KeyboardInterrupt:
        logging.warning("Stopped by user.")
        return 130
    except Exception as exc:  # noqa: BLE001 - show a friendly message for beginners
        logging.error("%s", exc)
        logging.debug("Full error details:", exc_info=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
