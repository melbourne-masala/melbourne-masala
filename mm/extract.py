"""Use Claude to pull event details out of an Instagram post (caption + poster
image) or a web page. Returns a list of plain dicts, one per event found,
or None if Claude could not be asked (so the caller can retry later)."""
import base64
import json
import re
import sys

from . import config
from .events import today_melbourne

CATEGORIES = ["indian_music", "comedy", "temple", "festival", "cricket", "afl", "other"]

PROMPT = """You find upcoming events for Melbourne Masala, an Instagram page about \
what's on in Melbourne for the Indian and South Asian community (and big Melbourne \
events like cricket and AFL).

Today in Melbourne is {today}. {when}

Read the content below{image_note} and list every UPCOMING event it announces that \
takes place in Melbourne or elsewhere in Victoria, Australia.

Rules:
- Only use facts that are clearly stated. Never guess a date, time, price or venue: \
leave a field as "" if it is not stated.
- If a date has no year, choose the next occurrence on or after the post date.
- A festival or program running over several days is ONE event: use its first \
upcoming day as the date and give the full date range in details.
- Skip routine recurring services (daily or weekly poojas, regular prayer or kirtan \
times) unless it is a special occasion.
- Skip: past events, recaps, ongoing sales, discount codes and product or food \
promotions (but a market, pop-up, expo or food festival with a date and place IS \
an event), events outside Victoria, giveaways or promotions that \
are not an event, and posts too vague to have a date.
- category is one of: {categories}.
- details: one or two short sentences (lineup, what to expect, age limit), only \
from the content.

Answer with ONLY a JSON array (no other text). Each item:
{{"title": "", "date": "YYYY-MM-DD", "time": "", "venue": "", "price": "", \
"ticket_url": "", "details": "", "category": ""}}
If there are no qualifying events, answer [].

CONTENT ({source}):
{content}"""


def _parse(text: str):
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or not it.get("title") or not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}", str(it.get("date", ""))):
            continue
        cat = str(it.get("category", "other")).strip().lower()
        it["category"] = cat if cat in CATEGORIES else "other"
        out.append({k: str(it.get(k, "") or "").strip() for k in
                    ["title", "date", "time", "venue", "price", "ticket_url", "details", "category"]})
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
        msg = client.messages.create(model=config.CLAUDE_MODEL, max_tokens=2000,
                                     messages=[{"role": "user", "content": blocks}])
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    except Exception as exc:
        print(f"  Claude could not read {source}: {exc}", file=sys.stderr)
        return None  # None = try again next run; [] = read fine, no events
    return _parse(text)
