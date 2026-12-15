"""Find a real Melbourne background photo for an event: the venue's own landmark
when it is famous (Crown and the Yarra, MCG, Federation Square...), otherwise
the nearest well-known Melbourne view. Only photos whose own description says
Melbourne are used. Photos come free from Pixabay (or Pexels); the photographer
is credited on the image and in the caption."""
import io
import json
import sys
from datetime import datetime, timedelta, timezone

import requests
from PIL import Image

from . import config
from .events import Event

# Every background must be recognisably Melbourne. If the event's own place
# can't be found, these well-known Melbourne views are used, by category.
FALLBACK_QUERIES = {
    "indian_music": ["Melbourne city night lights", "Melbourne skyline night"],
    "comedy": ["Melbourne city night lights", "Melbourne skyline night"],
    "temple": ["Melbourne skyline sunset", "Melbourne city"],
    "festival": ["Melbourne city night lights", "Melbourne skyline night"],
    "cricket": ["Melbourne Cricket Ground", "MCG Melbourne"],
    "afl": ["Melbourne Cricket Ground", "MCG Melbourne"],
    "welcome": ["Melbourne skyline", "Yarra River Melbourne"],
    "other": ["Melbourne skyline night", "Yarra River Melbourne"],
}
ALWAYS = ["Melbourne skyline", "Yarra River Melbourne", "Melbourne city skyline night"]

# A photo only counts if its description mentions one of these.
MELBOURNE_WORDS = [
    "melbourne", "yarra", "southbank", "flinders", "federation square", "st kilda",
    "docklands", "eureka", "princes bridge", "hosier lane", "mcg",
    "melbourne cricket ground", "fitzroy", "carlton", "brunswick", "richmond",
]

QUERY_PROMPT = """Suggest a stock-photo search (2 to 6 words) for the background \
of an Instagram post about an event in Melbourne, Australia. The photo MUST show \
a real, recognisable Melbourne place.

- Use the venue's own landmark if it is famous (e.g. "Crown Melbourne Yarra \
River night", "Melbourne Cricket Ground", "Federation Square Melbourne", "Flinders \
Street Station", "St Kilda pier Melbourne", "Docklands Melbourne night").
- Otherwise use the nearest famous Melbourne area or view (e.g. "Southbank \
Melbourne night", "Melbourne skyline sunset", "Melbourne laneway").
- Always include the word Melbourne (or a Melbourne landmark name).
- Never people's names, brand names or things like food or concerts.

Answer with the search words only.

Event: {title}
Venue: {venue}
Category: {category}"""


def _load_used():
    try:
        return set(json.loads(config.USED_PHOTOS_JSON.read_text()))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def mark_used(photo_id):
    if not photo_id:
        return
    used = _load_used()
    used.add(str(photo_id))
    config.USED_PHOTOS_JSON.write_text(json.dumps(sorted(used)[-2000:]))


def search_words(e: Event) -> str:
    if e.photo and not e.photo.startswith("http"):
        return e.photo if "melbourne" in e.photo.lower() else f"{e.photo} Melbourne"
    if config.ANTHROPIC_API_KEY:
        try:
            import anthropic
            msg = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY).messages.create(
                model=config.CLAUDE_MODEL, max_tokens=40,
                messages=[{"role": "user", "content": QUERY_PROMPT.format(
                    title=e.title, venue=e.venue or "unknown", category=e.category)}])
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            words = text.strip().strip('".').splitlines()[0][:80] if text.strip() else ""
            if words:
                return words if any(w in words.lower() for w in MELBOURNE_WORDS) \
                    else f"{words} Melbourne"
        except Exception as exc:
            print(f"  photo search words: Claude failed ({exc})", file=sys.stderr)
    return _fallbacks(e)[0]


def _fallbacks(e: Event):
    return FALLBACK_QUERIES.get(e.category, FALLBACK_QUERIES["other"]) + ALWAYS


def is_melbourne(p) -> bool:
    """Trust a photo only if its own description or page name says Melbourne."""
    text = f"{p.get('alt', '')} {p.get('url', '')}".lower().replace("-", " ")
    return any(w in text for w in MELBOURNE_WORDS)


CHECK_PROMPT = """You are choosing a background photo for an Instagram post about an event.

Event: {title}
Venue: {venue}

Look at the photo and answer with exactly one word:
- VENUE: it shows this venue, or the area right around it.
- GENERAL: a general Melbourne view (skyline, Yarra River, city streets at night)
  where no other specific attraction is the main subject.
- WRONG: it mainly shows a different specific place or landmark (for example a
  different building, Luna Park, a different museum or stadium), or it is not Melbourne,
  or it would mislead people about where the event is."""


def photo_fits(img, e: Event):
    """Ask Claude to look at the photo. Returns 'VENUE', 'GENERAL', 'WRONG',
    or 'UNKNOWN' when Claude can't be asked (then the text checks alone decide)."""
    if not config.ANTHROPIC_API_KEY:
        return "UNKNOWN"
    try:
        import anthropic, base64
        small = img.copy()
        small.thumbnail((768, 768))
        buf = io.BytesIO()
        small.save(buf, "JPEG", quality=85)
        msg = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY).messages.create(
            model=config.CLAUDE_MODEL, max_tokens=5,
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.standard_b64encode(buf.getvalue()).decode()}},
                {"type": "text", "text": CHECK_PROMPT.format(title=e.title, venue=e.venue or "Melbourne")}]}])
        word = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip().upper()
        for w in ("VENUE", "GENERAL", "WRONG"):
            if w in word:
                return w
    except Exception as exc:
        print(f"  photo check failed ({exc})", file=sys.stderr)
    return "UNKNOWN"


def _vivid(img):
    try:
        from .festive import colourfulness
        return colourfulness(img)
    except Exception:
        return 0.0


def _download(url):
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content)).convert("RGB")


def _load_cache():
    try:
        return json.loads(config.PHOTO_CACHE_JSON.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_cache(cache):
    cutoff = datetime.now(timezone.utc) - timedelta(days=2)
    cache = {k: v for k, v in cache.items()
             if datetime.fromisoformat(v["at"]) > cutoff}
    config.PHOTO_CACHE_JSON.write_text(json.dumps(cache, indent=1))


def _pixabay(query):
    r = requests.get("https://pixabay.com/api/", params={
        "key": config.PIXABAY_API_KEY, "q": query[:100], "image_type": "photo",
        "orientation": "vertical", "safesearch": "true", "per_page": 30,
        "min_height": 1000}, timeout=30)
    r.raise_for_status()
    hits = r.json().get("hits", [])
    if len(hits) < 5:  # few tall photos: allow wide ones too (they get cropped)
        r = requests.get("https://pixabay.com/api/", params={
            "key": config.PIXABAY_API_KEY, "q": query[:100], "image_type": "photo",
            "safesearch": "true", "per_page": 30}, timeout=30)
        r.raise_for_status()
        seen = {h["id"] for h in hits}
        hits += [h for h in r.json().get("hits", []) if h["id"] not in seen]
    return [{"id": f"pb-{h['id']}", "name": h.get("user", ""), "site": "Pixabay",
             "url": h.get("pageURL", ""), "alt": h.get("tags", ""),
             "image": h.get("largeImageURL", "")} for h in hits]


def _pexels(query):
    r = requests.get("https://api.pexels.com/v1/search",
                     headers={"Authorization": config.PEXELS_API_KEY},
                     params={"query": query, "orientation": "portrait", "per_page": 20,
                             "size": "large"}, timeout=30)
    r.raise_for_status()
    return [{"id": f"px-{p['id']}", "name": p.get("photographer", ""), "site": "Pexels",
             "url": p.get("url", ""), "alt": p.get("alt", ""),
             "image": p["src"].get("large2x") or p["src"].get("original", "")}
            for p in r.json().get("photos", [])]


def _search(query, cache):
    """Photos from every photo site we have a key for, cached for 24 hours."""
    hit = cache.get(query)
    if hit and datetime.fromisoformat(hit["at"]) > datetime.now(timezone.utc) - timedelta(hours=24):
        return hit["photos"]
    photos = []
    if config.PIXABAY_API_KEY:
        photos += _pixabay(query)
    if config.PEXELS_API_KEY:
        photos += _pexels(query)
    cache[query] = {"at": datetime.now(timezone.utc).isoformat(), "photos": photos}
    return photos


def background_for(e: Event):
    """Returns (image, credit) where credit is {"id", "name", "url"} or None.
    (None, None) when there is no photo: the plain design is used instead."""
    if e.photo.startswith("http"):  # your own photo
        try:
            return _download(e.photo), None
        except Exception as exc:
            print(f"  could not download your photo: {exc}", file=sys.stderr)
            return None, None
    if not (config.PIXABAY_API_KEY or config.PEXELS_API_KEY):
        return None, None

    used = _load_used()
    cache = _load_cache()
    first = search_words(e)
    queries = list(dict.fromkeys([first] + _fallbacks(e)))   # in order, no repeats
    checks = 0
    for qi, query in enumerate(queries):
        try:
            results = _search(query, cache)
        except Exception as exc:
            print(f"  photo search failed for '{query}': {exc}", file=sys.stderr)
            _save_cache(cache)
            return None, None
        local = [p for p in results if is_melbourne(p)]
        fresh = [p for p in local if p["id"] not in used] or local
        if not fresh:
            print(f"  no Melbourne photos for '{query}', trying the next search")
            continue
        accepted = []
        for p in fresh[:3]:
            try:
                img = _download(p["image"])
            except Exception as exc:
                print(f"  could not download photo: {exc}", file=sys.stderr)
                continue
            verdict = photo_fits(img, e) if checks < 8 else "UNKNOWN"
            checks += 1
            # The event's own search may give the venue or a general view; the
            # fallback searches must give a general view (never another landmark).
            ok = verdict in ("VENUE", "GENERAL") or verdict == "UNKNOWN"
            print(f"  photo '{query}' -> {p['url']} [{verdict}]")
            if ok:
                accepted.append((verdict == "VENUE", _vivid(img), img, p))
        if accepted:
            # Prefer the venue itself, then the most colourful picture.
            accepted.sort(key=lambda a: (a[0], a[1]), reverse=True)
            _, _, img, p = accepted[0]
            _save_cache(cache)
            return img, {"id": p["id"], "name": p["name"], "url": p["url"], "site": p["site"]}
    _save_cache(cache)
    return None, None


def add_credit(caption: str, credit) -> str:
    """Put 'Photo: X on Pexels' just above the hashtags."""
    if not credit:
        return caption
    site = credit.get("site", "Pixabay")
    line = f"📸 Photo: {credit['name']} on {site}" if credit.get("name") else f"📸 Photo via {site}"
    lines = caption.rstrip().split("\n")
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip() and not lines[i].strip().startswith("#"):
            lines.insert(i + 1, line)
            break
    else:
        lines.append(line)
    return "\n".join(lines)[:2200]
