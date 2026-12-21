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

# Every background must be recognisably Melbourne. After the event's own search
# (its venue or area), these Melbourne scenes are tried, in an order that changes
# from event to event, so posts don't all end up with the same skyline.
FALLBACK_QUERIES = {
    "indian_music": ["Southbank Melbourne night", "Melbourne city night lights",
                     "Flinders Street Station night", "Melbourne laneway night",
                     "Melbourne skyline night", "Docklands Melbourne night"],
    "comedy": ["Melbourne laneway", "Hosier Lane Melbourne", "Melbourne street night",
               "Flinders Street Station Melbourne", "Melbourne tram night"],
    "temple": ["Melbourne sunset", "Royal Botanic Gardens Melbourne", "Melbourne park",
               "Melbourne skyline sunrise", "Fitzroy Gardens Melbourne"],
    "festival": ["Federation Square Melbourne", "Melbourne city lights", "Melbourne fireworks",
                 "Southbank Melbourne", "Melbourne Christmas lights", "Docklands Melbourne"],
    "cricket": ["Melbourne Cricket Ground", "MCG Melbourne", "Yarra Park Melbourne"],
    "afl": ["Melbourne Cricket Ground", "MCG Melbourne", "Yarra Park Melbourne"],
    "deal": ["Melbourne tram", "Melbourne city street", "Bourke Street Melbourne",
             "Melbourne Central", "Melbourne skyline"],
    "welcome": ["Melbourne skyline", "Yarra River Melbourne", "Flinders Street Station Melbourne"],
    "other": ["Melbourne tram", "Melbourne laneway", "Brighton bathing boxes Melbourne",
              "St Kilda Melbourne", "Docklands Melbourne", "Southbank Melbourne"],
}
ALWAYS = ["Melbourne skyline", "Yarra River Melbourne", "Flinders Street Station Melbourne",
          "Federation Square Melbourne", "Melbourne tram", "Melbourne laneway",
          "Southbank Melbourne", "Docklands Melbourne", "St Kilda Melbourne",
          "Melbourne city", "Melbourne Australia", "Melbourne skyline night"]
LAST_PICTURE_NOTE = ""  # what happened with the last picture, for the run summary
RECENT = 40   # a photo is never reused within the last 40 photos used

# A photo only counts if its description mentions one of these.
MELBOURNE_WORDS = [
    "melbourne", "yarra", "southbank", "flinders", "federation square", "st kilda",
    "docklands", "eureka", "princes bridge", "hosier lane", "mcg",
    "melbourne cricket ground", "fitzroy", "carlton", "brunswick", "richmond",
    "brighton bathing", "hosier", "bourke street", "collins street",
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
    """Photo ids in the order they were used (oldest first)."""
    try:
        return [str(i) for i in json.loads(config.USED_PHOTOS_JSON.read_text())]
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def mark_used(photo_id):
    if not photo_id:
        return
    used = [i for i in _load_used() if i != str(photo_id)]
    used.append(str(photo_id))
    config.USED_PHOTOS_JSON.write_text(json.dumps(used[-3000:]))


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


def _rotate(items, seed):
    if not items:
        return items
    import hashlib
    k = int(hashlib.md5(seed.encode()).hexdigest(), 16) % len(items)
    return items[k:] + items[:k]


def _fallbacks(e: Event):
    """Category scenes then general Melbourne scenes, each list rotated by the event,
    so different events start from different views."""
    cat = FALLBACK_QUERIES.get(e.category, FALLBACK_QUERIES["other"])
    seed = e.id or e.title
    return list(dict.fromkeys(_rotate(list(cat), seed) + _rotate(list(ALWAYS), seed + "*")))


def is_melbourne(p) -> bool:
    """Trust a photo only if its own description or page name says Melbourne."""
    text = f"{p.get('alt', '')} {p.get('url', '')}".lower().replace("-", " ")
    return any(w in text for w in MELBOURNE_WORDS)


CHECK_PROMPT = """You are choosing a background photo for an Instagram post about an event.

Event: {title}
Venue: {venue}

Look at the photo and answer with exactly one word:
- VENUE: it shows this venue, or the area right around it.
- GENERAL: a recognisable Melbourne scene that isn't another event venue: the
  skyline, Yarra River, bridges, city streets, laneways and street art, trams,
  Flinders Street Station, Federation Square, Southbank, Docklands, St Kilda,
  beaches, Brighton bathing boxes, parks and gardens, city lights or fireworks.
- WRONG: it mainly shows a different place where events are held (another
  stadium, theatre, museum, temple, church or Luna Park), or it is not Melbourne,
  or people or brand logos are the main subject."""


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
        "orientation": "vertical", "safesearch": "true", "per_page": 100,
        "min_height": 1000}, timeout=30)
    r.raise_for_status()
    hits = r.json().get("hits", [])
    if len(hits) < 15:  # few tall photos: allow wide ones too (they get cropped)
        r = requests.get("https://pixabay.com/api/", params={
            "key": config.PIXABAY_API_KEY, "q": query[:100], "image_type": "photo",
            "safesearch": "true", "per_page": 100}, timeout=30)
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
    global LAST_PICTURE_NOTE
    LAST_PICTURE_NOTE = ""
    if config.PHOTO_SOURCE == "ai" and not config.OPENAI_API_KEY:
        LAST_PICTURE_NOTE = ("Real photo: PHOTO_SOURCE is 'ai' but the OPENAI_API_KEY secret "
                             "is not reaching the robot (check its exact name under Repository secrets).")
    elif config.PHOTO_SOURCE != "ai" and config.OPENAI_API_KEY:
        LAST_PICTURE_NOTE = f"Real photo: the PHOTO_SOURCE variable is '{config.PHOTO_SOURCE}'."
    elif not config.OPENAI_API_KEY:
        LAST_PICTURE_NOTE = "Real photo: no OPENAI_API_KEY secret found, so AI pictures are off."
    if config.PHOTO_SOURCE == "ai" and config.OPENAI_API_KEY:
        try:
            from .ai_image import ai_background
            result = ai_background(e)
            LAST_PICTURE_NOTE = "AI picture (OpenAI)."
            return result
        except Exception as exc:
            LAST_PICTURE_NOTE = f"Real photo, because the AI picture failed: {exc}"
            print(f"  AI picture failed ({exc}); using a real Melbourne photo instead",
                  file=sys.stderr)
    if not (config.PIXABAY_API_KEY or config.PEXELS_API_KEY):
        return None, None

    used_list = _load_used()
    used = set(used_list)
    cache = _load_cache()
    first = search_words(e)
    queries = list(dict.fromkeys([first] + _fallbacks(e)))   # in order, no repeats
    checks, spare, failures = 0, {}, 0
    for query in queries:
        try:
            results = _search(query, cache)
        except Exception as exc:
            print(f"  photo search failed for '{query}': {exc}", file=sys.stderr)
            failures += 1
            if failures >= 3:
                break
            continue
        local = [p for p in results if is_melbourne(p)]
        for p in local:
            if p["id"] in used:
                spare.setdefault(p["id"], p)
        fresh = _rotate([p for p in local if p["id"] not in used], e.id or e.title)
        if not fresh:
            print(f"  no new Melbourne photos for '{query}', trying the next search")
            continue
        found = _pick(fresh[:3], e, checks)
        checks += min(3, len(fresh))
        if found:
            _save_cache(cache)
            return found
        if checks >= 15:
            break
    # Every Melbourne photo we found has been used before: take the one used
    # longest ago, but never one of the last RECENT photos.
    recent = set(used_list[-RECENT:])
    order = {pid: i for i, pid in enumerate(used_list)}
    old = sorted((p for pid, p in spare.items() if pid not in recent),
                 key=lambda p: order.get(p["id"], -1))
    found = _pick(old[:3], e, 0) if old else None
    _save_cache(cache)
    if found:
        print("  reusing an older photo (no new Melbourne photos left for these searches)")
        return found
    return None, None


def _pick(candidates, e, checks):
    """Download and check candidates; return (img, credit) for the best one, or None."""
    accepted = []
    for p in candidates:
        try:
            img = _download(p["image"])
        except Exception as exc:
            print(f"  could not download photo: {exc}", file=sys.stderr)
            continue
        verdict = photo_fits(img, e) if checks < 15 else "UNKNOWN"
        checks += 1
        print(f"  photo {p['url']} [{verdict}]")
        if verdict in ("VENUE", "GENERAL", "UNKNOWN"):
            accepted.append((verdict == "VENUE", _vivid(img), img, p))
    if not accepted:
        return None
    # Prefer the venue itself, then the most colourful picture.
    accepted.sort(key=lambda a: (a[0], a[1]), reverse=True)
    _, _, img, p = accepted[0]
    return img, {"id": p["id"], "name": p["name"], "url": p["url"], "site": p["site"]}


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
