"""
Generate the blog post with the Groq API.

Groq uses an OpenAI-compatible chat-completions endpoint. The model name is
read from GROQ_MODEL in .env so you can change it without editing code.
"""

import json
import logging
import re
import time
import unicodedata

import requests

import config

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_TIMEOUT_SECONDS = 120

# Target length is 700-1000 words, but models cannot count words exactly
# (for example 1011 words was rejected before). Accept a small margin so a
# nearly perfect post is not thrown away and regenerated.
MIN_WORDS = 700
MAX_WORDS = 1000
WORD_COUNT_MARGIN = 100

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")

SYSTEM_PROMPT = (
    "You are an experienced Hinglish blog writer for Indian students and young "
    "readers. You write natural Roman-script Hinglish: Hindi words written in "
    "English letters, mixed with normal English, the way young Indians write on "
    "social media. You never use Devanagari script. You write original content, "
    "never copy article text, and never invent facts, statistics, names, prices "
    "or dates. You follow the requested JSON format exactly and return only "
    "valid JSON."
)

JSON_SHAPE = """
{
  "title": "Catchy Hinglish title in Roman script",
  "meta_description": "Hinglish SEO meta description, about 140-160 characters",
  "labels": ["label one", "label two", "label three"],
  "image_keyword": "short English image search phrase",
  "html": "<p>Short intro...</p><h2>Section</h2><p>Text...</p>"
}
"""


class BlogWriterError(RuntimeError):
    """Raised when Groq cannot produce a usable blog post."""


def _rate_limit_wait(response: requests.Response, default: float = 60.0) -> float:
    """Respect the wait time Groq suggests after a 429 rate-limit error."""
    match = re.search(
        r"try again in ([0-9.]+)\s*s",
        response.text or "",
        re.IGNORECASE,
    )
    if match:
        return min(float(match.group(1)) + 1.0, 90.0)
    return default


def _post_groq(messages: list[dict], temperature: float = 0.75, max_tokens: int = 5000) -> str:
    """Call Groq with retries for network errors and temporary server errors."""
    if not config.GROQ_API_KEY:
        raise BlogWriterError("GROQ_API_KEY is missing in .env")

    payload = {
        "model": config.GROQ_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    # GPT-OSS models spend a lot of tokens on hidden reasoning. Keep it low so
    # the JSON blog post itself fits inside the output budget.
    if config.GROQ_MODEL.startswith("openai/gpt-oss"):
        payload["reasoning_effort"] = "low"
    headers = {
        "Authorization": f"Bearer {config.GROQ_API_KEY}",
        "Content-Type": "application/json",
    }

    last_error = None
    for attempt in range(1, config.MAX_RETRIES + 1):
        retry_wait = None
        try:
            response = requests.post(
                GROQ_URL,
                headers=headers,
                json=payload,
                timeout=GROQ_TIMEOUT_SECONDS,
            )
        except requests.RequestException as exc:
            last_error = exc
        else:
            if response.status_code == 401:
                raise BlogWriterError(
                    "Groq rejected the API key (401). Check GROQ_API_KEY in .env."
                )
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = BlogWriterError(
                    f"Groq temporary error {response.status_code}: {response.text[:200]}"
                )
                if response.status_code == 429:
                    retry_wait = _rate_limit_wait(response)
            elif response.status_code >= 400:
                raise BlogWriterError(
                    f"Groq API error {response.status_code}: {response.text[:300]}"
                )
            else:
                try:
                    data = response.json()
                    content = data["choices"][0]["message"]["content"]
                except (ValueError, KeyError, IndexError, TypeError) as exc:
                    last_error = BlogWriterError(f"Unexpected Groq response: {exc}")
                else:
                    if content and content.strip():
                        return content
                    last_error = BlogWriterError("Groq returned an empty response.")

        if attempt < config.MAX_RETRIES:
            wait = retry_wait or config.RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
            logging.warning(
                "Groq request failed (%s). Retry %d/%d in %.1fs...",
                last_error,
                attempt + 1,
                config.MAX_RETRIES,
                wait,
            )
            time.sleep(wait)

    raise BlogWriterError(
        f"Groq request failed after {config.MAX_RETRIES} attempts: {last_error}"
    )


def _extract_json(text: str) -> dict:
    """Read JSON even if the model wrapped it in markdown code fences."""
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            return json.loads(cleaned[start : end + 1])
        raise


def _clean_html(raw_html: str) -> str:
    """Remove unsafe tags and markdown leftovers from the generated body."""
    body = str(raw_html or "").strip()
    body = re.sub(r"```(?:html)?", "", body, flags=re.IGNORECASE)
    body = body.replace("```", "")
    body = re.sub(r"</?(?:html|head|body)\b[^>]*>", "", body, flags=re.IGNORECASE)
    body = re.sub(r"<script\b[^>]*>.*?</script>", "", body, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(r"<style\b[^>]*>.*?</style>", "", body, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(
        r"<(?:iframe|object|embed|form|button)\b[^>]*>.*?</(?:iframe|object|embed|form|button)>",
        "",
        body,
        flags=re.IGNORECASE | re.DOTALL,
    )
    body = re.sub(
        r"<(?:iframe|object|embed|form|input|button)\b[^>]*/?>",
        "",
        body,
        flags=re.IGNORECASE,
    )
    body = re.sub(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", body, flags=re.IGNORECASE)
    body = re.sub(
        r"(href|src)\s*=\s*([\"'])\s*javascript:[^\"']*\2",
        r'\1="#"',
        body,
        flags=re.IGNORECASE,
    )
    # The writer must not add its own images; we add one Pixabay image later.
    body = re.sub(r"<img\b[^>]*>", "", body, flags=re.IGNORECASE)
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body.strip()


def _word_count(body: str) -> int:
    text = re.sub(r"<[^>]+>", " ", body)
    text = re.sub(r"&[a-zA-Z]+;|&#\d+;", " ", text)
    return len(re.findall(r"[A-Za-z0-9']+", text))


def _validate_post(data: dict) -> list[str]:
    """Return a list of problems. An empty list means the post is usable."""
    if not isinstance(data, dict):
        return ["The response is not a JSON object."]

    issues = []
    title = str(data.get("title", "")).strip()
    description = str(data.get("meta_description", "")).strip()
    labels = data.get("labels")
    image_keyword = str(data.get("image_keyword", "")).strip()
    body = _clean_html(data.get("html") or data.get("content") or "")

    if not title:
        issues.append("title is missing")
    elif len(title) > 120:
        issues.append("title is longer than 120 characters")

    if not description:
        issues.append("meta_description is missing")
    elif not 50 <= len(description) <= 180:
        issues.append("meta_description should be roughly 140-160 characters")

    clean_labels = []
    if not isinstance(labels, list):
        issues.append("labels must be a list")
    else:
        for label in labels:
            text = str(label).strip()
            if text and text.lower() not in {item.lower() for item in clean_labels}:
                clean_labels.append(text)
        if not 3 <= len(clean_labels) <= 5:
            issues.append("labels must contain 3-5 short tags")

    if not image_keyword:
        issues.append("image_keyword is missing")
    elif not 2 <= len(image_keyword.split()) <= 8:
        issues.append("image_keyword should be 2-8 words")
    elif re.search(r"[^\x00-\x7F]", image_keyword):
        issues.append("image_keyword must be in English (Roman script only)")

    # The whole post must be Hinglish in Roman letters, not Devanagari.
    label_text = " ".join(clean_labels)
    if _DEVANAGARI.search(f"{title} {description} {label_text} {image_keyword} {body}"):
        issues.append(
            "write in Roman-script Hinglish only; Devanagari characters are not allowed"
        )

    if not body:
        issues.append("html body is missing")
    else:
        if re.search(r"<h1\b", body, re.IGNORECASE):
            issues.append("html must not contain an h1 (Blogger uses the title as h1)")

        found_tags = {
            tag.lower() for tag in re.findall(r"<\s*([a-zA-Z][a-zA-Z0-9]*)\b", body)
        }
        allowed_tags = {"p", "h2", "ul", "ol", "li", "strong", "em", "a", "br"}
        extra_tags = sorted(found_tags - allowed_tags)
        if extra_tags:
            issues.append("html contains unsupported tags: " + ", ".join(extra_tags))

        h2_count = len(re.findall(r"<h2\b", body, flags=re.IGNORECASE))
        if not 4 <= h2_count <= 6:
            issues.append(f"html should have 4-6 h2 sections, found {h2_count}")

        h2_titles = re.findall(
            r"<h2\b[^>]*>(.*?)</h2>",
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )
        plain_h2 = " ".join(re.sub(r"<[^>]+>", " ", item) for item in h2_titles)
        if not re.search(
            r"\b(faq|faqs|questions?|sawaal|sawal|poochh|puchh|prashn)\b",
            plain_h2,
            re.IGNORECASE,
        ):
            issues.append("html should include one FAQ section with an h2 heading")
        if body.count("?") < 2:
            issues.append("the FAQ should contain at least 2 questions")

        has_markdown = (
            re.search(r"(^|\n)\s{0,3}#{1,6}\s", body)
            or re.search(r"(^|\n)\s*[-*+]\s+\S", body)
            or re.search(r"\[[^\]]+\]\([^)]+\)", body)
            or "**" in body
        )
        if has_markdown:
            issues.append("html must not contain markdown")

        words = _word_count(body)
        min_allowed = MIN_WORDS - WORD_COUNT_MARGIN
        max_allowed = MAX_WORDS + WORD_COUNT_MARGIN
        if not min_allowed <= words <= max_allowed:
            issues.append(
                f"body should be {MIN_WORDS}-{MAX_WORDS} words, found {words}"
            )
        if "<p" not in body.lower():
            issues.append("html should contain paragraph tags")

    if not issues:
        data["title"] = title
        data["meta_description"] = description
        data["labels"] = clean_labels
        data["image_keyword"] = image_keyword
        data["html"] = body
        data["slug"] = slugify(title)

    return issues


def write_blog(topic: str) -> dict:
    """Ask Groq for a complete post and retry if the JSON or rules are wrong."""
    user_prompt = f"""
Write one complete, SEO-friendly blog post in Hinglish.

Niche: {config.NICHE}
Today's trending topic or headline: {topic}
Audience: Indian students and young readers.

Language rules:
- Hinglish means Hindi words written in Roman/English letters, mixed with English.
- Example tone: "Aaj ke time mein AI tools ne students ki life kaafi easy bana di hai."
- NEVER use Devanagari script (no Hindi letters). Roman script only.
- Friendly, simple and conversational, like explaining something to a friend.
- Use the trending topic only as inspiration. Write original content; do not copy any article text.
- Do not invent facts, statistics, prices, dates, names or quotes. If you are unsure, keep it general.

Structure:
- Catchy Hinglish title, honest and clear, no clickbait.
- Short intro of 2-3 sentences.
- 4-6 H2 sections in total, with practical tips, examples and bullet lists.
- Include one H2 section for a short FAQ with 2-3 questions.
  Use <p><strong>Question?</strong></p><p>Answer...</p> for the FAQ.
- Finish with a conclusion and a friendly call to action.
- Aim for 850-950 words in total. Never go below 800 or above 1000.
  Count the words in the html before returning.
- 3-5 short labels/tags, each 1-3 words.
- One English image search keyword (2-5 words) for Pixabay.
- Meta description in Hinglish, around 140-160 characters.

HTML rules:
- Return only the body HTML, without html, head or body tags.
- Allowed tags: p, h2, ul, ol, li, strong, em, a and br.
- Do not use h1, h3, images, tables, scripts, styles or markdown.
- The app adds the Pixabay image later, so do not add an image or credit line.

Return JSON exactly in this shape:
{JSON_SHAPE}
""".strip()

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]
    last_issues = []

    for attempt in range(1, 4):
        logging.info("Writing blog (attempt %d/3)...", attempt)
        raw = _post_groq(messages)

        try:
            data = _extract_json(raw)
            issues = _validate_post(data)
        except (json.JSONDecodeError, ValueError) as exc:
            issues = [f"invalid JSON: {exc}"]
        else:
            if not issues:
                logging.info(
                    "Blog generated: %s (%d words)",
                    data["title"],
                    _word_count(data["html"]),
                )
                return data

        last_issues = issues
        logging.warning("Blog output needs fixes: %s", "; ".join(issues))
        messages.append({"role": "assistant", "content": raw})
        messages.append(
            {
                "role": "user",
                "content": (
                    "Your last answer was not acceptable because: "
                    + "; ".join(issues)
                    + ". Fix every issue. Return ONLY the corrected JSON object with "
                    "no markdown fences. Use Roman-script Hinglish only (no Devanagari). "
                    "Keep 850-950 words (never below 800 or above 1000) and 4-6 H2 "
                    "sections, including the FAQ. Count the words before returning."
                ),
            }
        )

    raise BlogWriterError(
        "Could not generate a valid blog after 3 attempts. Last issues: "
        + "; ".join(last_issues)
    )


def _normalize_topic(topic: str) -> str:
    return re.sub(r"\s+", " ", str(topic or "").lower()).strip()


def generate_topic_idea(niche: str, used_topics: list[str]) -> str:
    """Fallback: ask Groq for one fresh topic idea."""
    avoid = "\n".join(f"- {topic}" for topic in used_topics[-40:]) or "(none)"
    prompt = f"""
Suggest one fresh blog topic for this niche: {niche}.
Audience: Indian students and young readers.

Do not repeat any of these used topics:
{avoid}

Rules:
- The topic must be about AI tools, technology news, or student career/education tips.
- Write the topic in Hinglish (Roman script) or English. Do not use Devanagari.
- Keep it specific enough for a 700-1000 word article.
- Do not invent a news event or a fake fact.

Return JSON exactly like this:
{{"topic": "A specific, useful blog topic"}}
""".strip()

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    used = {_normalize_topic(topic) for topic in used_topics}

    for attempt in range(1, 4):
        raw = _post_groq(messages, temperature=0.9, max_tokens=300)
        try:
            data = _extract_json(raw)
            topic = str(data.get("topic", "")).strip().strip('"')
        except (json.JSONDecodeError, ValueError, AttributeError):
            topic = ""

        if (
            topic
            and 8 <= len(topic) <= 140
            and _normalize_topic(topic) not in used
            and not _DEVANAGARI.search(topic)
        ):
            return topic

        logging.warning("Groq topic idea was not usable (attempt %d/3).", attempt)
        messages.append({"role": "assistant", "content": raw})
        messages.append(
            {
                "role": "user",
                "content": (
                    "Return only valid JSON with a fresh, specific Roman-script topic "
                    "that is not in the used list. Shape: {\"topic\": \"...\"}"
                ),
            }
        )

    raise BlogWriterError("Groq could not suggest a fresh topic after 3 attempts.")


def slugify(text: str) -> str:
    """Make a safe filename from the blog title."""
    value = unicodedata.normalize("NFKD", str(text or ""))
    value = value.encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return (value[:70].rstrip("-") or "blog-post")
