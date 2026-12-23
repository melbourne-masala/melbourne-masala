"""Read the Instagram accounts and websites listed in data/sources.csv and turn
what they announce into events waiting for approval.

data/seen.json remembers which posts and page versions were already read,
so each post is only sent to Claude once."""
import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from . import config
from .events import Event, fill_blanks, find_duplicate, is_duplicate, today_melbourne
from .extract import extract_events
from .read_instagram import ReaderError, download_image, recent_posts
from .read_web import fetch, fingerprint, json_ld_events, links, page_text

MAX_POST_AGE_DAYS = 45      # older posts rarely announce upcoming events
HORIZON_DAYS = 365          # keep events up to a year ahead (posting waits until 30 days out)


def load_sources():
    if not config.SOURCES_CSV.exists():
        return []
    with config.SOURCES_CSV.open(newline="", encoding="utf-8-sig") as f:
        rows = []
        for r in csv.DictReader(f):
            kind = (r.get("type") or "").strip().lower()
            src = (r.get("source") or "").strip()
            if kind in ("instagram", "website") and src and not src.startswith("#"):
                rows.append({"type": kind, "source": src,
                             "category": (r.get("category") or "").strip().lower(),
                             "name": (r.get("name") or "").strip(),
                             "follow": (r.get("follow") or "").strip()})
        return rows


def _load_seen():
    try:
        data = json.loads(config.SEEN_JSON.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    data.setdefault("instagram", {})
    data.setdefault("web", {})
    return data


def _save_seen(seen):
    ig = seen["instagram"]
    if len(ig) > 3000:  # keep the file small
        seen["instagram"] = dict(sorted(ig.items(), key=lambda kv: kv[1])[-2000:])
    config.SEEN_JSON.write_text(json.dumps(seen, indent=1, sort_keys=True))


def _to_event(item, event_id, source, credit, default_category, fallback_url):
    cat = item.get("category") or ""
    if default_category and cat in ("", "other"):
        cat = default_category
    return Event(id=event_id, approved="no", category=cat or "other",
                 title=item["title"], date=item["date"], end_date=item.get("end_date", ""),
                 time=item["time"],
                 venue=item["venue"], price=item["price"],
                 ticket_url=item["ticket_url"] or fallback_url,
                 details=item["details"], source=source, credit=credit)


def _in_range(e: Event):
    """Upcoming (or still running, for deals and multi-day items) and not too far away."""
    d = e.event_date
    today = today_melbourne()
    return d is not None and today <= (e.last_date or d) and d <= today + timedelta(days=HORIZON_DAYS)


def _short_id(*parts):
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def read_instagram_source(src, seen, known):
    handle = "@" + src["source"].lstrip("@")
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_POST_AGE_DAYS)
    added = []
    posts = recent_posts(handle)
    print(f"Instagram {handle}: {len(posts)} recent posts")
    for post in posts:
        if post["id"] in seen["instagram"]:
            continue
        try:
            when = datetime.fromisoformat(post["timestamp"].replace("+0000", "+00:00"))
        except ValueError:
            when = datetime.now(timezone.utc)
        if when < cutoff:
            seen["instagram"][post["id"]] = post["timestamp"]
            continue
        image, itype = (download_image(post["image_url"]) if post["image_url"] else (None, None))
        items = extract_events(post["caption"], source=f"Instagram post by {handle}",
                               posted_on=when.date().isoformat(), image=image,
                               image_type=itype or "image/jpeg")
        if items is None:
            continue  # Claude could not be reached: try this post again next time
        seen["instagram"][post["id"]] = post["timestamp"]
        for n, item in enumerate(items):
            e = _to_event(item, f"ig-{post['id']}-{n}", f"instagram:{handle}", handle,
                          src["category"], post["permalink"])
            if _in_range(e):
                _add_or_merge(e, known, added)
    return added


def _add_or_merge(e, known, added):
    """New item: add it. Same sale or event found again this run: keep one row, filling in
    any details the first post was missing."""
    dup = find_duplicate(e, known + added)
    if dup is None:
        added.append(e)
    elif any(dup is a for a in added):
        fill_blanks(dup, e)


MAX_FOLLOWED_LINKS = 25


def _events_from_page(url, html, seen):
    """Events on one page: built-in event data first, else Claude (only if the
    page changed since last time). Returns (items, how) or (None, why)."""
    items = json_ld_events(html)
    if items:
        return items, "event data"
    text = page_text(html)
    fp = fingerprint(text)
    if seen["web"].get(url) == fp:
        return None, "unchanged"
    items = extract_events(text, source=f"web page {url}")
    if items is None:
        return None, "Claude unavailable"
    seen["web"][url] = fp
    return items, "Claude"


def read_website_source(src, seen, known):
    url = src["source"]
    domain = urlparse(url).netloc.replace("www.", "")
    credit = src["name"] or domain
    html = fetch(url)

    pages = [(url, html)]
    if src["follow"]:
        # The listing page only has summaries: open each matching event page.
        targets = links(html, url, src["follow"])[:MAX_FOLLOWED_LINKS]
        print(f"Website {domain}: following {len(targets)} links containing '{src['follow']}'")
        pages = []
        for link in targets:
            try:
                pages.append((link, fetch(link)))
            except Exception as exc:
                print(f"  could not open {link}: {exc}")

    added = []
    for page_url, page_html in pages:
        items, how = _events_from_page(page_url, page_html, seen)
        if items is None:
            continue
        print(f"  {page_url}: {len(items)} events ({how})")
        for item in items:
            e = _to_event(item, f"web-{_short_id(url, item['title'], item['date'])}",
                          f"website:{domain}", credit, src["category"], page_url)
            if _in_range(e):
                _add_or_merge(e, known, added)
    return added


def read_sources(known):
    """Returns (new_events, problems)."""
    sources = load_sources()
    if not sources:
        return [], []
    seen = _load_seen()
    added, problems = [], []
    for src in sources:
        try:
            if src["type"] == "instagram":
                added += read_instagram_source(src, seen, known + added)
            else:
                added += read_website_source(src, seen, known + added)
        except ReaderError as exc:
            problems.append(str(exc))
        except Exception as exc:
            problems.append(f"{src['source']}: {exc}")
        _save_seen(seen)
    for p in problems:
        print(f"PROBLEM: {p}")
    return added, problems
