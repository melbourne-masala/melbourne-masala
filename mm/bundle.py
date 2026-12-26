"""Group posts: approved items of the same kind on the same day become ONE carousel
(a cover + one slide per item) instead of many separate posts.

- deals / sales on the same start date -> one "Sales" carousel
- Indian movies released on the same date -> one "New desi movies" carousel
- events on the same weekday (Mon-Thu) -> one "What's on" carousel
  (Fri-Sun events go in the Thursday weekend carousel; ones added after it is posted
  get their own carousel)
Community notices and safety alerts are never grouped. At most 9 items (Instagram's
limit is 10 pictures, one of them the cover). BUNDLE_MIN (default 2) sets how many
items it takes to group them; BUNDLES = no switches grouping off."""
import json
import sys
from datetime import timedelta

from . import config
from .events import Event

MAX_ITEMS = 9


def group_of(e: Event):
    c = (e.category or "").lower()
    if c in ("info", "welcome") or e.format.strip().lower() == "reel" or e.image_url:
        return None
    if c == "deal":
        return "deal"
    if c == "movie":
        return "movie"
    return "event"


def weekend_posted(day) -> bool:
    """Has the weekend carousel covering this Friday-Sunday already been posted?"""
    friday = day - timedelta(days=day.weekday() - 4)
    try:
        done = json.loads((config.ROOT / "data" / "weekends.json").read_text())
    except (FileNotFoundError, ValueError):
        return False
    return bool(done.get(friday.isoformat(), {}).get("media_id"))


def find_bundle(ready):
    """If the next item to post has same-day siblings of its kind, return them all."""
    if not config.BUNDLES or not ready:
        return None
    first = ready[0]
    g = group_of(first)
    if not g or not first.event_date:
        return None
    # Fri-Sun events belong to the weekend carousel. Once that is out, extra ones for the same
    # day are grouped into a carousel of their own.
    if g == "event" and first.event_date.weekday() >= 4 and not weekend_posted(first.event_date):
        return None
    items = [e for e in ready if group_of(e) == g and e.date == first.date]
    return items[:MAX_ITEMS] if len(items) >= max(2, config.BUNDLE_MIN) else None


def headline(kind, items):
    d = items[0].event_date
    if kind == "deal":
        if (d.month, d.day) == (12, 26):
            return "Boxing Day Sales", "Deal alert"
        return f"{len(items)} Sales & Deals", "Deal alert"
    if kind == "movie":
        return "New Desi Movies", "Desi cinema"
    if (d.month, d.day) == (12, 26):
        return "Boxing Day Guide", "What's on"
    return f"What's On {d.strftime('%a %-d %b')}", "What's on"


def date_text(kind, items):
    d = items[0].event_date
    day = d.strftime("%a %-d %b")
    if kind == "deal":
        ends = {e.last_date for e in items if e.last_date and e.last_date != d}
        return f"From {day}" if ends else day
    if kind == "movie":
        return f"In cinemas {day}"
    return day


def post_key(kind, items):
    """Folder name for this carousel. A second carousel for the same day gets its own (-2, -3...)."""
    from .events import load_all_events
    base = f"{kind}-{items[0].date}"
    posts = {e.ig_media_id or e.posted_at for e in load_all_events()
             if e.is_posted and e.date == items[0].date and group_of(e) == kind}
    return base if not posts else f"{base}-{len(posts) + 1}"


def cover_event(kind, items, key=""):
    title, _ = headline(kind, items)
    names = "; ".join(e.title for e in items)
    scene = {"deal": "Cover of a carousel of several sales. One generous, styled arrangement mixing "
                     f"one or two products from each of these sales: {names}.",
             "movie": "Picture idea: a glamorous Melbourne cinema foyer at night with popcorn and "
                      "a festive Indian movie-night mood; no posters with words.",
             "event": "Picture idea: a lively Melbourne evening with colourful lights and people "
                      "enjoying themselves."}[kind]
    return Event(id=f"group-{key or kind + '-' + items[0].date}", category={"deal": "deal", "movie": "movie"}.get(kind, "other"),
                 title=f"{title} in Melbourne", date=items[0].date, venue="Melbourne", details=scene)


GROUP_PROMPT = """You write one Instagram caption for Melbourne Masala ({handle}), a page for
Melbourne's Indian community. It goes with a carousel: a cover, then one slide per item.

Rules:
- First line: a catchy hook naming what this is and the day (one or two emoji).
- Then each item, numbered with 1️⃣ 2️⃣ 3️⃣..., in the order given: its name on one line, then one
  line with the key facts (offer or price, suburb, dates and times). Use ONLY the facts given.
- For sales: end with "Offers can change or sell out, so check before you go."
- For sales, also add the line "Pictures are illustrative, not actual stock."
- Never drop a condition or exclusion stated in the facts (limits, exclusions, "while stock lasts").
- Then: "Save this post and share it with your shopping/movie/weekend crew 👇" (pick one).
- A blank line, then 8 to 12 hashtags including #MelbourneMasala #Melbourne #DesiMelbourne.
- Never tag or mention any account, organiser or website. Plain text, under 2,000 characters.
Reply with the caption only."""


def template_caption(kind, items, title, when):
    keys = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]
    parts = [f"{title} in Melbourne ✨ {when}", ""]
    for k, e in zip(keys, items):
        span = e.pretty_date() if not e.end_date else f"{e.pretty_date()} to {e.last_date.strftime('%a %-d %b')}"
        parts += [f"{k} {e.title}", " · ".join(x for x in [e.price, e.venue, span, e.time] if x), ""]
    if kind == "deal":
        parts.append("Offers can change or sell out, so check before you go.")
        parts.append("Pictures are illustrative, not actual stock.")
    parts += ["Save this post and share it with your crew 👇", "",
              "#MelbourneMasala #Melbourne #DesiMelbourne #MelbourneDeals #WhatsOnMelbourne"]
    return "\n".join(parts)


def write_caption(kind, items):
    from .captions import _tidy
    title, _ = headline(kind, items)
    when = date_text(kind, items)
    facts = [f"Carousel: {title} ({when})", ""]
    for i, e in enumerate(items, 1):
        span = e.pretty_date() if not e.end_date else f"{e.pretty_date()} to {e.last_date.strftime('%a %-d %b %Y')}"
        facts.append(f"{i}. {e.title} | offer/price: {e.price or ''} | {e.venue or ''} | {span} | "
                     f"{e.time or ''} | {e.details or ''}")
    if config.ANTHROPIC_API_KEY:
        try:
            import anthropic
            msg = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY).messages.create(
                model=config.CLAUDE_MODEL, max_tokens=1800,
                system=GROUP_PROMPT.format(handle=config.IG_HANDLE),
                messages=[{"role": "user", "content": "Write the caption.\n\n" + "\n".join(facts)}])
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            if text.strip():
                return _tidy(text)
        except Exception as exc:
            print(f"Claude caption failed ({exc}); using template.", file=sys.stderr)
    return template_caption(kind, items, title, when)
