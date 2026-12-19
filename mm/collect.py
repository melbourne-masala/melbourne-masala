"""Find upcoming Melbourne events and add them to data/events.csv with
approved = no, ready for you to review.

Sources: Ticketmaster (search words in data/search_terms.csv) plus the
Instagram accounts and websites listed in data/sources.csv.

    python -m mm.collect
"""
import csv
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

from . import config
from .events import Event, is_duplicate, load_all_events, load_events, save_events
from .sources import read_sources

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


def ticketmaster_events(existing):
    if not config.TICKETMASTER_API_KEY:
        print("TICKETMASTER_API_KEY not set: skipping Ticketmaster.")
        return []
    added = []
    for keyword, category in _terms():
        found = fetch(keyword, category)
        print(f"Ticketmaster '{keyword}': {len(found)} events")
        for e in found:
            if not is_duplicate(e, existing + added):
                added.append(e)
        time.sleep(0.3)  # stay well under Ticketmaster's rate limit
    return added


def main():
    existing = load_all_events()  # includes the archive, so old events aren't re-added
    added, problems = [], []

    try:
        added += ticketmaster_events(existing)
    except Exception as exc:
        problems.append(f"Ticketmaster: {exc}")

    found, more_problems = read_sources(existing + added)
    added += found
    problems += more_problems

    # Always save: this also moves posted and past events to data/archive.
    save_events(load_events() + added)
    print(f"\nAdded {len(added)} new events for review.")

    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"## {len(added)} new events waiting for your approval\n\n")
            for e in added:
                via = f" via {e.credit}" if e.credit else ""
                f.write(f"- **{e.title}**: {e.pretty_date()}, {e.venue} ({e.category}{via})\n")
            if added:
                f.write("\nOpen `data/events.csv` and change `no` to `yes` for the ones to post.\n")
            if problems:
                f.write("\n### Sources that could not be read\n\n")
                for p in problems:
                    f.write(f"- {p}\n")


if __name__ == "__main__":
    main()
