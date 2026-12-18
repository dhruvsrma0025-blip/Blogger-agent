"""
Central configuration for Blogger Agent.

All secrets and user settings are read from the .env file in this folder.
Never commit .env or the Google OAuth files to GitHub.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

# Load .env from this project folder, not from the terminal's current folder.
load_dotenv(dotenv_path=ENV_FILE)


def _get(name: str, default: str = "") -> str:
    """Read an environment variable and remove accidental spaces."""
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    return value if value else default


# --- Main settings -----------------------------------------------------------
GROQ_API_KEY = _get("GROQ_API_KEY")
GROQ_MODEL = _get("GROQ_MODEL", "openai/gpt-oss-120b")
PIXABAY_API_KEY = _get("PIXABAY_API_KEY")
UNSPLASH_ACCESS_KEY = _get("UNSPLASH_ACCESS_KEY")
BLOG_ID = _get("BLOG_ID")
NICHE = _get(
    "NICHE",
    "AI tools, technology news and student career tips for Indian students",
)

# Portfolio link. It is added to every alternate published post.
PORTFOLIO_URL = _get(
    "PORTFOLIO_URL",
    "https://portfolio-dhruvsrma0025-8249.vercel.app/",
)

# --- Optional Google Custom Search settings ---------------------------------
GOOGLE_API_KEY = _get("GOOGLE_API_KEY")
GOOGLE_CX = _get("GOOGLE_CX")

# --- Optional OAuth credentials from .env ------------------------------------
# Used when client_secret.json and token.json are not present (for example in
# GitHub Actions). All three values must be set together.
GOOGLE_CLIENT_ID = _get("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = _get("GOOGLE_CLIENT_SECRET")
GOOGLE_REFRESH_TOKEN = _get("GOOGLE_REFRESH_TOKEN")

# --- Topic discovery settings (edit these freely) ---------------------------
# Country code for Google Trends. India = "IN".
TRENDING_GEO = _get("TREND_REGION", "IN")

# A trending headline is used only if it contains at least one of these
# words/phrases. English and Hindi (Devanagari) are both supported.
# Add or remove words here to change what counts as "related to the niche".
NICHE_KEYWORDS = [
    # AI and AI tools
    "AI", "artificial intelligence", "ChatGPT", "OpenAI", "Gemini", "Copilot",
    "Claude", "AI tool", "AI tools", "free AI", "machine learning",
    # Technology and gadgets
    "technology", "tech", "gadget", "gadgets", "smartphone", "smartphones",
    "mobile", "laptop", "laptops", "tablet", "earbuds", "smartwatch", "camera",
    "app", "apps", "Android", "iOS", "iPhone", "Google", "Microsoft", "Apple",
    "Samsung", "OnePlus", "WhatsApp", "Instagram", "YouTube", "Google Play",
    "App Store",
    # Coding and software
    "coding", "programming", "developer", "software", "Python",
    "web development", "data science", "cyber security", "cyber", "data breach",
    "scam", "fraud", "startup", "startups",
    # Jobs and career
    "job", "jobs", "hiring", "career", "internship", "internships", "placement",
    "placements", "recruitment", "salary", "resume", "interview",
    # Exams, education and students
    "exam", "exams", "exam result", "exam results", "admit card", "admission",
    "scholarship", "scholarships", "education", "student", "students", "college",
    "university", "course", "courses", "syllabus", "NEET", "JEE", "CUET",
    "UPSC", "SSC", "board exam",
    # Free tools and learning
    "free tool", "free tools", "online tool", "learning", "skill", "skills",
    "certificate", "certification",
    # Common Hindi news words (Devanagari)
    "एआई", "कृत्रिम बुद्धिमत्ता", "चैटजीपीटी", "टेक्नोलॉजी", "तकनीक", "गैजेट",
    "गैजेट्स", "स्मार्टफोन", "मोबाइल", "लैपटॉप", "ऐप", "ऐप्स", "कोडिंग",
    "प्रोग्रामिंग", "नौकरी", "नौकरियां", "करियर", "इंटर्नशिप", "प्लेसमेंट",
    "भर्ती", "परीक्षा", "परीक्षाएं", "परीक्षा परिणाम", "एडमिट कार्ड", "प्रवेश",
    "स्कॉलरशिप", "शिक्षा", "छात्र", "छात्रों", "कॉलेज", "विश्वविद्यालय", "कोर्स",
    "सिलेबस", "फ्री टूल", "फ्री टूल्स", "सीखें", "स्किल", "साइबर", "ठगी",
    "धोखाधड़ी",
]

# Used only when no trending headline matches NICHE_KEYWORDS.
# The topic finder makes at most MAX_TOPIC_SEARCHES requests per run.
FALLBACK_SEARCH_QUERIES = [
    "AI tools for students India",
    "technology jobs internships exams India",
]
MAX_TOPIC_SEARCHES = 2

# --- Files and folders -------------------------------------------------------
OUTPUT_DIR = BASE_DIR / "output"
USED_TOPICS_FILE = BASE_DIR / "used_topics.json"
PORTFOLIO_STATE_FILE = BASE_DIR / "portfolio_state.json"
LAST_PUBLISHED_FILE = BASE_DIR / "last_published.json"
CLIENT_SECRET_FILE = BASE_DIR / "client_secret.json"
TOKEN_FILE = BASE_DIR / "token.json"

# --- Google / network settings ----------------------------------------------
BLOGGER_SCOPE = "https://www.googleapis.com/auth/blogger"
REQUEST_TIMEOUT = 30          # seconds
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 2.0


def ensure_output_dir() -> None:
    """Create the output/ folder if it does not exist."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def validate(require_blogger: bool = True) -> None:
    """
    Check the most important settings before the run starts.

    A dry run only needs Groq. A real run also needs Blogger settings.
    """
    problems = []

    if not GROQ_API_KEY:
        problems.append("GROQ_API_KEY is missing in .env")

    if not NICHE:
        problems.append("NICHE is missing in .env")

    if require_blogger:
        if not BLOG_ID:
            problems.append("BLOG_ID is missing in .env")
        has_env_login = bool(
            GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET and GOOGLE_REFRESH_TOKEN
        )
        if not TOKEN_FILE.exists() and not CLIENT_SECRET_FILE.exists() and not has_env_login:
            problems.append(
                "Google OAuth is not set up. Add client_secret.json "
                "(or token.json after the first login), or set "
                "GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and GOOGLE_REFRESH_TOKEN in .env."
            )

    if problems:
        raise RuntimeError(
            "Configuration problem(s):\n- "
            + "\n- ".join(problems)
            + "\n\nSee .env.example and README.md for setup steps."
        )
