"""Settings for Melbourne Masala. Everything secret comes from environment
variables (GitHub Secrets when running in GitHub Actions)."""
import os
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
EVENTS_CSV = ROOT / "data" / "events.csv"
SEARCH_TERMS_CSV = ROOT / "data" / "search_terms.csv"
POSTS_DIR = ROOT / "docs" / "posts"
FONTS_DIR = ROOT / "assets" / "fonts"

TZ = ZoneInfo("Australia/Melbourne")

# --- Instagram -------------------------------------------------------------
IG_ACCESS_TOKEN = os.environ.get("IG_ACCESS_TOKEN", "").strip()
IG_USER_ID = os.environ.get("IG_USER_ID", "").strip()
GRAPH_VERSION = os.environ.get("GRAPH_VERSION", "v24.0").strip()
IG_HANDLE = os.environ.get("IG_HANDLE", "@melbourne.masala").strip()

# --- Claude (captions) -----------------------------------------------------
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5").strip()

# --- Event collection ------------------------------------------------------
TICKETMASTER_API_KEY = os.environ.get("TICKETMASTER_API_KEY", "").strip()
COLLECT_DAYS_AHEAD = int(os.environ.get("COLLECT_DAYS_AHEAD", "60"))

# Reading other Instagram accounts (second Meta app, Facebook Login)
FB_READ_TOKEN = os.environ.get("FB_READ_TOKEN", "").strip()
IG_BUSINESS_ID = os.environ.get("IG_BUSINESS_ID", "").strip()
SOURCES_CSV = ROOT / "data" / "sources.csv"
SEEN_JSON = ROOT / "data" / "seen.json"
IG_POSTS_PER_ACCOUNT = int(os.environ.get("IG_POSTS_PER_ACCOUNT", "12"))

# Background photos: free from Pixabay (key at pixabay.com/api/docs) and/or Pexels
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY", "").strip()
USED_PHOTOS_JSON = ROOT / "data" / "used_photos.json"
PHOTO_CACHE_JSON = ROOT / "data" / "photo_cache.json"   # Pixabay asks for 24h caching
# Photographer credit on the image and caption. Off by default (Pixabay doesn't
# require it); set the GitHub variable SHOW_PHOTO_CREDIT to "yes" to show it.
SHOW_PHOTO_CREDIT = os.environ.get("SHOW_PHOTO_CREDIT", "no").strip().lower() in ("yes", "true", "1")

# Reels with music and Stories
# POST_AS_REEL: "no" (default) = photo posts and photo Stories, no music.
#               "auto" = every post becomes a Reel with soft music.
POST_AS_REEL = os.environ.get("POST_AS_REEL", "no").strip().lower() or "no"
# WEEKEND_REEL: "no" (default) = weekend carousel + photo Story of the cover.
#               "yes" = also a walkthrough Reel with music, used as the Story.
WEEKEND_REEL = os.environ.get("WEEKEND_REEL", "no").strip().lower() in ("yes", "true", "1", "auto")
POST_TO_STORY = os.environ.get("POST_TO_STORY", "yes").strip().lower() not in ("no", "false", "0")
REEL_SECONDS = int(os.environ.get("REEL_SECONDS", "12"))

# Post look with a photo: "festive" (cream & maroon, default), "bold" or "classic"
POST_STYLE = os.environ.get("POST_STYLE", "festive").strip().lower() or "festive"

# --- Posting rules ---------------------------------------------------------
POSTS_PER_RUN = int(os.environ.get("POSTS_PER_RUN", "1"))
# Only post events happening within this many days (closer events go first).
POST_WINDOW_DAYS = int(os.environ.get("POST_WINDOW_DAYS", "30"))

# Where Instagram downloads the post image from. In GitHub Actions this is
# worked out automatically from the repository; set it to override.
IMAGE_BASE_URL = os.environ.get("IMAGE_BASE_URL", "").strip().rstrip("/")
IN_GITHUB_ACTIONS = os.environ.get("GITHUB_ACTIONS") == "true"
GITHUB_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "")
GITHUB_REF_NAME = os.environ.get("GITHUB_REF_NAME", "main")

# Category -> (label shown on the poster, accent colour)
CATEGORIES = {
    "welcome": ("NAMASTE MELBOURNE", "#E8891A"),
    "indian_music": ("DESI MUSIC", "#E8891A"),
    "comedy": ("COMEDY", "#D9502E"),
    "temple": ("TEMPLE & FESTIVAL", "#C9A227"),
    "festival": ("FESTIVAL", "#7A1F2B"),
    "cricket": ("CRICKET", "#1F7A6B"),
    "afl": ("AFL", "#1B1F4B"),
    "other": ("WHAT'S ON", "#E8891A"),
    "deal": ("DEAL ALERT", "#E8891A"),
}


def category_info(category: str):
    return CATEGORIES.get((category or "other").strip().lower(), CATEGORIES["other"])
