"""Find upcoming Melbourne events on Ticketmaster and add them to
data/events.csv with approved = no, ready for you to review.

    python -m mm.collect

Search words and their categories live in data/search_terms.csv."""
import csv
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

from . import config
from .events import Event, load_events, save_events

API = "https://app.ticketmaster.com/discovery/v2/events.json"
MELBOURNE_LATLONG = "-37.8136,144.9631"
RADIUS_KM = "50"


def _terms():
    with config.SEARCH_TERMS_CSV.open(newline="", encoding="utf-8-sig") as f:
        return [(r["keyword"].strip(), (r.get("category") or "other").strip())
                for r in csv.DictReader(f) if r.get("keyword", "").strip()]


def _pretty_time(hhmmss: str) -> str:
    try:
        t = datetime.strptime(hhmmss, "%H:%M:%S")
        return t.strftime("%-I:%M %p").lower().replace(":00 ", " ")
    except ValueError:
        return ""


def _price(ev) -> str:
    ranges = ev.get("priceRanges") or []
    mins = [r["min"] for r in ranges if r.get("min")]
    if not mins:
        return ""
    low = min(mins)
    return f"From ${low:,.0f}" if low == int(low) else f"From ${low:,.2f}"


def _to_event(ev, category) -> Event | None:
    start = ev.get("dates", {}).get("start", {})
    day = start.get("localDate", "")
    if not day:
        return None
    venues = ev.get("_embedded", {}).get("venues", [])
    venue = ""
    if venues:
        v = venues[0]
        venue = ", ".join(x for x in [v.get("name", ""), v.get("city", {}).get("name", "")] if x)
    info = (ev.get("info") or ev.get("pleaseNote") or "").strip()
    return Event(
        id=f"tm-{ev['id']}",
        approved="no",
        category=category,
        title=ev.get("name", "").strip(),
        date=day,
        time=_pretty_time(start.get("localTime", "")),
        venue=venue,
        price=_price(ev),
        ticket_url=ev.get("url", ""),
        details=info[:400],
        source="ticketmaster",
    )


def fetch(keyword, category):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    params = {
        "apikey": config.TICKETMASTER_API_KEY,
        "keyword": keyword,
        "countryCode": "AU",
        "latlong": MELBOURNE_LATLONG,
        "radius": RADIUS_KM,
        "unit": "km",
        "startDateTime": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endDateTime": (now + timedelta(days=config.COLLECT_DAYS_AHEAD)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sort": "date,asc",
        "size": "50",
    }
    r = requests.get(API, params=params, timeout=30)
    if r.status_code != 200:
        print(f"  Ticketmaster error for '{keyword}': {r.status_code}", file=sys.stderr)
        return []
    events = r.json().get("_embedded", {}).get("events", [])
    return [e for e in (_to_event(ev, category) for ev in events) if e]


def main():
    if not config.TICKETMASTER_API_KEY:
        sys.exit("TICKETMASTER_API_KEY is not set.")
    existing = load_events()
    seen_ids = {e.id for e in existing}
    seen_names = {(e.title.lower(), e.date) for e in existing}

    added = []
    for keyword, category in _terms():
        found = fetch(keyword, category)
        print(f"'{keyword}': {len(found)} events")
        for e in found:
            key = (e.title.lower(), e.date)
            if e.id in seen_ids or key in seen_names:
                continue
            seen_ids.add(e.id)
            seen_names.add(key)
            added.append(e)
        time.sleep(0.3)  # stay well under Ticketmaster's rate limit

    if added:
        save_events(existing + added)
    print(f"\nAdded {len(added)} new events for review.")

    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"## {len(added)} new events waiting for your approval\n\n")
            for e in added:
                f.write(f"- **{e.title}**: {e.pretty_date()}, {e.venue} ({e.category})\n")
            if added:
                f.write("\nOpen `data/events.csv` and change `no` to `yes` for the ones to post.\n")


if __name__ == "__main__":
    main()
