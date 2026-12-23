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
# AI pictures from OpenAI (secret OPENAI_API_KEY). PHOTO_SOURCE: "ai" (default when the
# key is set) or "photos" (free real photos from Pixabay). If OpenAI fails, real photos are used.
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
PHOTO_SOURCE = (os.environ.get("PHOTO_SOURCE", "").strip().lower()
                or ("ai" if OPENAI_API_KEY else "photos"))
OPENAI_IMAGE_MODEL = os.environ.get("OPENAI_IMAGE_MODEL", "").strip() or "gpt-image-2.6-sunburst"
OPENAI_IMAGE_QUALITY = os.environ.get("OPENAI_IMAGE_QUALITY", "").strip() or "medium"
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
# Which events are posted as a Reel with music (the post, gently zooming; the Reel is
# also shared to the Story). GitHub variable REEL_CATEGORIES, comma separated:
#   bollywood (default) = Bollywood / desi music events
#   or any categories: indian_music, comedy, temple, festival, cricket, afl, other
#   all = every event (deals stay photos)      none = no Reels
# One event can be forced in events.csv: format = reel (waits until there is music)
# or format = photo.
REEL_CATEGORIES = {c.strip().lower() for c in
                   os.environ.get("REEL_CATEGORIES", "bollywood").split(",") if c.strip()}
POST_TO_STORY = os.environ.get("POST_TO_STORY", "yes").strip().lower() not in ("no", "false", "0")
REEL_SECONDS = int(os.environ.get("REEL_SECONDS", "15"))
# Seconds into each song where the Reel's music starts (skips quiet intros).
MUSIC_START = float(os.environ.get("MUSIC_START", "8"))

# Post look with a photo: "festive" (cream & maroon, default), "bold" or "classic"
POST_STYLE = os.environ.get("POST_STYLE", "festive").strip().lower() or "festive"

# --- Safety alerts (extreme heat, Total Fire Ban) ----------------------------
# ALERTS: "no" switches them off. ALERTS_AUTO: "no" = wait for your approval instead of
# posting straight away. HEAT_ALERT_C: forecast top (°C) that triggers a heat alert.
ALERTS = os.environ.get("ALERTS", "yes").strip().lower() not in ("no", "false", "0")
ALERTS_AUTO = os.environ.get("ALERTS_AUTO", "yes").strip().lower() not in ("no", "false", "0")
HEAT_ALERT_C = float(os.environ.get("HEAT_ALERT_C", "") or 36)
# How many days ahead to warn about heat (fire bans are declared the day before).
ALERT_DAYS_AHEAD = int(os.environ.get("ALERT_DAYS_AHEAD", "") or 3)

# --- Group posts --------------------------------------------------------------
# Same-day items of one kind (sales, movies, weekday events) become one carousel.
BUNDLES = os.environ.get("BUNDLES", "yes").strip().lower() not in ("no", "false", "0")
BUNDLE_MIN = int(os.environ.get("BUNDLE_MIN", "") or 2)

# DESIGN: "bright" (bold headline, brush strokes, colourful chips) or "classic" (Yatra One).
DESIGN = os.environ.get("DESIGN", "").strip().lower() or "bright"
STORY_RETRY = 30  # seconds to wait before trying a failed Story frame again
STORY_PAUSE = 3   # seconds between Story frames, keeps them in order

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
    "movie": ("NOW SHOWING", "#7A1F2B"),
    "info": ("COMMUNITY NOTICE", "#1F7A6B"),
}


def category_info(category: str):
    return CATEGORIES.get((category or "other").strip().lower(), CATEGORIES["other"])
