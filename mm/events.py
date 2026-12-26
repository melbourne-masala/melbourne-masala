"""The event list lives in data/events.csv. Each row is one post.

You approve a post by setting the `approved` column to `yes` (its own post and the
weekend roundup) or `weekend` (only in the weekend roundup).
The robot fills in `posted`, `ig_media_id` and `posted_at` after posting."""
import csv
import re
from dataclasses import dataclass, field, asdict, fields
from datetime import date, datetime, timedelta

from . import config

COLUMNS = [
    "id", "approved", "posted", "category", "title", "date", "end_date", "time", "venue",
    "price", "ticket_url", "details", "image_url", "photo", "format", "caption", "source", "credit",
    "ig_media_id", "posted_at",
]


@dataclass
class Event:
    id: str
    approved: str = "no"
    posted: str = ""
    category: str = "other"
    title: str = ""
    date: str = ""          # YYYY-MM-DD
    end_date: str = ""      # optional last day for multi-day events, YYYY-MM-DD
    time: str = ""          # free text, e.g. "7:30 pm"
    venue: str = ""
    price: str = ""
    ticket_url: str = ""
    details: str = ""       # anything else worth saying (lineup, dress code...)
    image_url: str = ""     # optional: your own public JPEG instead of the template
    photo: str = ""         # optional: background photo search words, or a link to your own photo
    format: str = ""        # optional: "photo" = photo post + photo Story, no Reel/music
    caption: str = ""       # optional: your own caption, used word for word
    source: str = "manual"
    credit: str = ""        # e.g. @organiser: shown as "Via @organiser" in the caption
    ig_media_id: str = ""
    posted_at: str = ""

    @property
    def is_approved(self) -> bool:
        return self.approved.strip().lower() in {"yes", "y", "true", "1", "now"}

    @property
    def post_now(self) -> bool:
        """approved = now: post at the next run, even if the event is more than
        POST_WINDOW_DAYS away."""
        return self.approved.strip().lower() == "now"

    @property
    def is_posted(self) -> bool:
        return self.posted.strip().lower() in {"yes", "y", "true", "1"}

    @property
    def event_date(self):
        try:
            return date.fromisoformat(self.date.strip())
        except ValueError:
            return None

    @property
    def last_date(self):
        try:
            return date.fromisoformat(self.end_date.strip())
        except ValueError:
            return self.event_date

    @property
    def for_weekend(self) -> bool:
        """approved = yes (single post + weekend roundup) or weekend (roundup only)."""
        return self.is_approved or self.approved.strip().lower() == "weekend"

    def pretty_date(self) -> str:
        d = self.event_date
        return d.strftime("%a %-d %b %Y") if d else self.date.strip()


def load_events(path=config.EVENTS_CSV):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        known = {f.name for f in fields(Event)}
        out = []
        for row in reader:
            clean = {k.strip(): (v or "").strip() for k, v in row.items() if k and k.strip() in known}
            if not clean.get("id") and not clean.get("title"):
                continue  # blank line
            if not clean.get("id"):
                clean["id"] = make_id(clean.get("title", ""), clean.get("date", ""))
            out.append(Event(**clean))
        return out


def _write(events, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for e in events:
            w.writerow(asdict(e))


# ---- archive: data/archive/posted_events.csv and expired_events.csv ----------------
ARCHIVE_DIR = config.ROOT / "data" / "archive"
POSTED_CSV = ARCHIVE_DIR / "posted_events.csv"     # posted (own post or weekend roundup)
EXPIRED_CSV = ARCHIVE_DIR / "expired_events.csv"   # date passed, never posted


def _roundup_ids():
    """Ids of events that went out in a weekend roundup that was posted."""
    import json
    try:
        weekends = json.loads((config.ROOT / "data" / "weekends.json").read_text())
    except (FileNotFoundError, ValueError):
        return {}
    out = {}
    for info in weekends.values():
        if info.get("media_id"):
            for i in info.get("events", []):
                out.setdefault(i, info.get("posted_at", ""))
    return out


def _where(e, today, roundups):
    """'posted', 'expired' or '' (stays in events.csv)."""
    if e.is_posted:
        return "posted"
    if e.approved.strip().lower() == "weekend" and e.id in roundups:
        return "posted"
    last = e.last_date
    if last is not None and last < today:
        return "expired"
    return ""


def _merge_archive(path, rows, sort_key):
    old = {e.id: e for e in load_events(path)}
    for e in rows:
        old[e.id] = e
    _write(sorted(old.values(), key=sort_key, reverse=True), path)  # newest first


def save_events(events, path=config.EVENTS_CSV):
    """Saves the list. Saving data/events.csv also moves finished rows to data/archive,
    so events.csv only shows what is still to review or post."""
    if path != config.EVENTS_CSV:
        return _write(events, path)
    today, roundups = today_melbourne(), _roundup_ids()
    keep, posted, expired = [], [], []
    for e in events:
        where = _where(e, today, roundups)
        if where == "posted":
            if not e.is_posted:          # weekend-only row that went out in a roundup
                e.posted = "roundup"
                e.posted_at = e.posted_at or roundups.get(e.id, "")
            posted.append(e)
        elif where == "expired":
            expired.append(e)
        else:
            keep.append(e)
    # Soonest event first; undated rows (like a welcome post) go at the top.
    keep.sort(key=lambda e: (e.event_date is not None, e.event_date or date.min,
                             e.last_date or date.min, e.title.lower()))
    _write(keep, path)
    if posted:
        _merge_archive(POSTED_CSV, posted, lambda e: (e.posted_at, e.date))
    if expired:
        _merge_archive(EXPIRED_CSV, expired, lambda e: (e.last_date or date.min, e.title.lower()))


def load_all_events():
    """events.csv plus the archive: for duplicate checks and the weekend roundup."""
    out, seen = [], set()
    for path in (config.EVENTS_CSV, POSTED_CSV, EXPIRED_CSV):
        for e in load_events(path):
            if e.id not in seen:
                seen.add(e.id)
                out.append(e)
    return out


def archive_files():
    return [p for p in (POSTED_CSV, EXPIRED_CSV) if p.exists()]


def make_id(title: str, day: str) -> str:
    slug = "".join(c if c.isalnum() else "-" for c in title.lower())
    slug = "-".join(p for p in slug.split("-") if p)[:40]
    return f"{day or 'nodate'}-{slug or 'event'}"


def _norm(title: str) -> str:
    return " ".join("".join(c if c.isalnum() else " " for c in title.lower()).split())


def _address_key(venue: str) -> str:
    """'352-356 Huntingdale Rd, Oakleigh South' -> '352-356 huntingdale' (street number + name)."""
    m = re.search(r"\b(\d+[a-z]?(?:\s*[-–]\s*\d+[a-z]?)?)\s+([a-z]{3,})", (venue or "").lower())
    if not m:
        return ""
    number = m.group(1).replace("–", "-").replace(" ", "")
    return number + " " + m.group(2)


def _overlap(a: Event, b: Event) -> bool:
    if not (a.event_date and b.event_date):
        return False
    return a.event_date <= (b.last_date or b.event_date) and b.event_date <= (a.last_date or a.event_date)


_NOTICE_WORDS = set("the freeway and for from with until road roads street closure closures closed close lane lanes "
                    "delay delays delayed works work min minute minutes major line lines train trains tram trams bus "
                    "buses replace replaces replacing between melbourne traffic heads avoid free public transport "
                    "extreme heat total fire ban "
                    "new year years eve".split())


def _same_place(a: str, b: str):
    """Are two notices about the same road, bridge or line? True / False, or None if the
    titles name no place."""
    import re
    x, y = [{w for w in re.findall(r"[a-z]{3,}", t.lower()) if w not in _NOTICE_WORDS} for t in (a, b)]
    if not x or not y:
        return None
    both = x & y
    return len(both) >= 2 or both == x or both == y


def find_duplicate(new: Event, existing):
    """The existing item that is the same event or sale, or None:
    same date and a very similar title, or (for deals) the same street address on
    overlapping dates, e.g. one warehouse sale announced by several posts."""
    from difflib import SequenceMatcher
    a = _norm(new.title)
    addr = _address_key(new.venue)
    for e in existing:
        if e.id == new.id:
            return e
        if addr and "deal" in (new.category, e.category) and new.category == e.category \
                and _address_key(e.venue) == addr and _overlap(new, e):
            return e
        if e.date != new.date or not e.date:
            continue
        b = _norm(e.title)
        if new.category == e.category == "info":     # e.g. two train lines with similar titles
            same = _same_place(new.title, e.title)
            if same or a == b:
                return e
            if same is False:
                continue
        if a and b and (a in b or b in a or SequenceMatcher(None, a, b).ratio() > 0.75):
            return e
    return None


def is_duplicate(new: Event, existing) -> bool:
    return find_duplicate(new, existing) is not None


def fill_blanks(target: Event, extra: Event):
    """Copy details the first find was missing (offer, time, link, longer details)."""
    for f in ("price", "time", "ticket_url", "end_date", "image_url"):
        if not getattr(target, f) and getattr(extra, f):
            setattr(target, f, getattr(extra, f))
    if len(extra.details or "") > len(target.details or ""):
        target.details = extra.details


def today_melbourne() -> date:
    return datetime.now(config.TZ).date()


def ready_to_post(events, today=None):
    """Approved, not yet posted, not in the past, within the posting window.
    Undated posts (like the welcome post) go first, then soonest events.
    Anything already in the posted archive is skipped, so uploading an older copy of
    events.csv can never post the same thing twice."""
    today = today or today_melbourne()
    done = {e.id for e in load_events(POSTED_CSV)}
    horizon = today + timedelta(days=config.POST_WINDOW_DAYS)
    ready = []
    for e in events:
        if not e.is_approved or e.is_posted or e.id in done:
            continue
        d, last = e.event_date, e.last_date
        if d is not None and ((last or d) < today or (d > horizon and not e.post_now)):
            continue
        ready.append(e)
    # "now" rows first, then undated posts, then soonest events.
    ready.sort(key=lambda e: (not e.post_now, e.event_date is not None, e.event_date or today))
    return ready
