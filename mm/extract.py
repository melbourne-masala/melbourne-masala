"""Use Claude to pull event details out of an Instagram post (caption + poster
image) or a web page. Returns a list of plain dicts, one per event found,
or None if Claude could not be asked (so the caller can retry later)."""
import base64
import json
import re
import sys

from . import config
from .events import today_melbourne

CATEGORIES = ["indian_music", "comedy", "temple", "festival", "cricket", "afl", "other",
              "deal", "movie", "info"]

PROMPT = """You find upcoming events, deals and important notices for Melbourne Masala, an \
Instagram page about what's on in Melbourne for the Indian and South Asian community (and \
big Melbourne events like cricket and AFL, and things any Melburnian would enjoy).

Today in Melbourne is {today}. {when}

Read the content below{image_note} and list every item of these kinds:

1. EVENTS that take place in Melbourne or elsewhere in Victoria, Australia: concerts, \
dance nights (Bollywood, bhangra, garba), comedy, temple and festival events, markets, \
expos, food festivals, sport, community and family events.
2. DEALS (category "deal") that people in Melbourne can actually use: store and warehouse \
sales in Victoria, restaurant or cafe specials and freebies in Victoria, Indian grocery \
specials, cheap flights from Melbourne (especially to India or South Asia), and \
Australia-wide sales that work in Victoria. Only include a deal that has a clear timing \
(a start date, an end date, "today", "this weekend" or "this week"). For a deal: date = \
the start date, or the post date if it is already running; end_date = the last day if \
stated; price = the offer (e.g. "50% off", "$10 biryani"); venue = the store, restaurant \
and suburb, or "Online"; details = the key conditions \
and exclusions; title = short, product first, max 45 characters (e.g. "Infinity Furniture Sale").
3. INDIAN MOVIE RELEASES in Melbourne cinemas (category "movie"): date = release date, \
venue = the cinema or chain.
4. IMPORTANT COMMUNITY NOTICES for Indians in Victoria (category "info"): Indian consulate \
camps and passport, OCI or visa notices, festival-day temple timings, and safety \
changes for a big community event. date = the day it applies.
5. TRANSPORT AND TRAFFIC NOTICES for Melbourne and Victoria (category "info"), only ones that \
affect a lot of people: freeway, bridge or tunnel closures and expected delays; main roads or \
city streets closed for a day or more; buses replacing trains; tram lines not running; free \
or extra public transport; road closures for big events (New Year's Eve, the Grand Final, \
marathons, festivals). date = the first day, end_date = the last day, time = the start and \
finish times, venue = the road or line and the suburbs, price = "", title = the place first \
and max 45 characters (e.g. "West Gate Bridge: Lane Closures"), details = what is closed, the \
expected delay and the official alternative, only if stated. Skip minor works: parking, \
footpaths, noise, single local streets, and short overnight lane closures. If a page lists \
many, give the 8 that affect the most people. If a transport page shows dates with no year \
and nothing else on it makes the year clear, skip that item.

Rules:
- Only use facts that are clearly stated. Never guess a date, time, price or venue: \
leave a field as "" if it is not stated.
- If a date has no year, choose the next occurrence on or after the post date.
- A festival or program running over several days is ONE item: use its first upcoming \
day as the date and its last day as end_date.
- Skip routine recurring services (daily or weekly poojas, regular prayer or kirtan \
times) unless it is a special occasion.
- Skip: past or expired items, recaps, referral or sign-up codes, affiliate "shop now" \
posts with no real offer, giveaways that need you to follow, like or tag, events and \
in-store deals outside Victoria, and posts too vague to have a date.
- category is one of: {categories}.
- details: one or two short sentences (lineup, what to expect, age limit, conditions), \
only from the content.

Answer with ONLY a JSON array (no other text). Each item:
{{"title": "", "date": "YYYY-MM-DD", "end_date": "", "time": "", "venue": "", "price": "", \
"ticket_url": "", "details": "", "category": ""}}
If there is nothing that qualifies, answer [].

CONTENT ({source}):
{content}"""


def _parse(text: str):
    m = re.search(r"\[.*\]", text, re.S)
    cut = text[text.find("["):text.rfind("}") + 1] + "]" if "[" in text and "}" in text else ""
    raw = m.group(0) if m else cut      # an answer that was cut off keeps its complete items
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or not it.get("title") or not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}", str(it.get("date", ""))):
            continue
        cat = str(it.get("category", "other")).strip().lower()
        it["category"] = cat if cat in CATEGORIES else "other"
        row = {k: str(it.get(k, "") or "").strip() for k in
               ["title", "date", "end_date", "time", "venue", "price", "ticket_url", "details", "category"]}
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["end_date"]) or row["end_date"] <= row["date"]:
            row["end_date"] = ""
        out.append(row)
    return out


def extract_events(content: str, source: str, posted_on: str = "",
                   image: bytes | None = None, image_type: str = "image/jpeg"):
    if not config.ANTHROPIC_API_KEY:
        print("ANTHROPIC_API_KEY not set: cannot read posts or pages.", file=sys.stderr)
        return None
    import anthropic
    prompt = PROMPT.format(
        today=today_melbourne().isoformat(),
        when=f"The post was published on {posted_on}." if posted_on else "",
        image_note=" (and the attached poster image)" if image else "",
        categories=", ".join(CATEGORIES),
        source=source,
        content=content[:15000] or "(no text)",
    )
    blocks = []
    if image:
        blocks.append({"type": "image", "source": {
            "type": "base64", "media_type": image_type,
            "data": base64.standard_b64encode(image).decode()}})
    blocks.append({"type": "text", "text": prompt})
    try:
        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        msg = client.messages.create(model=config.CLAUDE_MODEL, max_tokens=5000,
                                     messages=[{"role": "user", "content": blocks}])
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    except Exception as exc:
        print(f"  Claude could not read {source}: {exc}", file=sys.stderr)
        return None  # None = try again next run; [] = read fine, no events
    return _parse(text)
