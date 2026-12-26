"""Write the Instagram caption with Claude. Falls back to a simple template
if no ANTHROPIC_API_KEY is set or the API call fails."""
import re
import sys

from . import config
from .events import Event

SYSTEM_PROMPT = f"""You write Instagram captions for Melbourne Masala ({config.IG_HANDLE}), \
a page that tells Melbourne's Indian and South Asian community what's on: Indian \
concerts and singers, comedians, temple and festival events, cricket, AFL and other \
Melbourne events.

Voice: warm, upbeat, community-minded, a touch of desi flavour (an occasional Hindi/Punjabi \
word like "yaar" or "chalo" is fine), never cheesy or spammy.

Strict rules:
- Use ONLY the facts given. Never invent or guess dates, times, prices, venues, lineups, \
ages or ticket status. If a fact is missing, leave it out.
- Plain text only, no markdown, no asterisks.
- Never mention or @-tag any other account, organiser, page or website as a source.
- Structure:
  1. A hook line (one or two emoji max).
  2. Two or three short sentences about the event.
  3. A details block, one item per line, only for facts provided:
     📅 date  ⏰ time  📍 venue  🎟️ price  🔗 ticket link (write the link exactly as given)
  4. A short call to action (tag a friend, save this post, see you there).
  5. One line: "Details can change, so check the official page before you go."
  6. A blank line, then 8 to 15 relevant hashtags, always including #MelbourneMasala \
#Melbourne #DesiMelbourne.
- For a DEAL: say exactly what the offer is, where (store or restaurant and suburb, or \
online) and until when, plus the key conditions. Swap the details block for: \
🏷️ offer  📍 where  ⏳ until  🔗 link. Swap line 5 for "Offers can change or sell out, \
so check the terms before you go. Pictures are illustrative."
- For a MOVIE: film name, language, release date and cinemas; no plot spoilers.
- For a COMMUNITY NOTICE (info): calm, clear and factual: what, who it is for, when, \
where and what to bring or do. No hype and no emoji in the first line.
- For a TRANSPORT or TRAFFIC notice (also info): first say which road, bridge or line, and \
from when to when. Then the closures and expected delays, then "What you can do:" with 3 to 5 \
short tips, one per line (another route or transport named in the facts, allow extra time, \
check the Transport Victoria website before you leave). Never invent a detour, a delay or a \
replacement service.
- Keep the whole caption under 1,500 characters.
- Output the caption only, nothing before or after it."""

WELCOME_SYSTEM_PROMPT = SYSTEM_PROMPT.replace(
    "Strict rules:",
    "This post is not an event: it introduces the page. Explain what followers will get "
    "and invite them to follow and to send event tips by DM. Skip the details block and "
    "the 'details can change' line.\n\nStrict rules:")


def _public_link(url: str) -> str:
    """Ticket links only: a link to someone's Instagram/Facebook post would reveal the source."""
    u = (url or "").lower()
    return "" if any(d in u for d in ("instagram.com", "facebook.com", "fb.me", "instagr.am")) else url


def _facts(e: Event) -> str:
    lines = [f"Category: {e.category}", f"Event: {e.title}"]
    for label, value in [("Date", e.pretty_date()), ("Time", e.time), ("Venue", e.venue),
                         ("Price", e.price), ("Ticket link", _public_link(e.ticket_url)),
                         ("Other details", e.details)]:
        if value:
            lines.append(f"{label}: {value}")
    return "\n".join(lines)


def template_caption(e: Event) -> str:
    if e.category == "welcome":
        body = e.details or "Your desi guide to what's on in Melbourne."
        return (f"Namaste Melbourne! 🙏\n\n{body}\n\nFollow {config.IG_HANDLE} and DM us "
                "your event tips.\n\n#MelbourneMasala #Melbourne #DesiMelbourne "
                "#IndiansInMelbourne #MelbourneEvents")
    parts = [f"{e.title} ✨", ""]
    if e.details:
        parts += [e.details, ""]
    for emoji, value in [("📅", e.pretty_date()), ("⏰", e.time), ("📍", e.venue),
                         ("🎟️", e.price), ("🔗", _public_link(e.ticket_url))]:
        if value:
            parts.append(f"{emoji} {value}")
    parts += ["", "Tag a friend you're taking! 👇",
              "Details can change, so check the official page before you go.", "",
              "#MelbourneMasala #Melbourne #DesiMelbourne #MelbourneEvents #WhatsOnMelbourne"]
    return "\n".join(parts)


def _tidy(text: str) -> str:
    text = text.strip().replace("**", "")
    # No @-tags of other accounts: drop any line that mentions one.
    own = config.IG_HANDLE.lower()
    def foreign(line):
        return any(m.lower().rstrip(".") != own
                   for m in re.findall(r"(?<![\w/])@[A-Za-z0-9_.]+", line))
    text = "\n".join(l for l in text.split("\n") if not foreign(l))
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    # Instagram allows at most 30 hashtags; keep the first 30.
    tags = re.findall(r"#\w+", text)
    for extra in tags[30:]:
        text = text.replace(extra, "", 1)
    return text[:2200].strip()


def write_caption(e: Event) -> str:
    if not config.ANTHROPIC_API_KEY:
        print("ANTHROPIC_API_KEY not set: using the simple caption template.", file=sys.stderr)
        return template_caption(e)
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        msg = client.messages.create(
            model=config.CLAUDE_MODEL,
            max_tokens=1000,
            system=WELCOME_SYSTEM_PROMPT if e.category == "welcome" else SYSTEM_PROMPT,
            messages=[{"role": "user", "content": "Write the caption for this post.\n\n" + _facts(e)}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        if text.strip():
            return _tidy(text)
    except Exception as exc:  # never let a caption problem block the post
        print(f"Claude caption failed ({exc}); using template.", file=sys.stderr)
    return template_caption(e)


WEEKEND_PROMPT = f"""You write the caption for Melbourne Masala's ({config.IG_HANDLE}) weekly \
"What's on in Melbourne this weekend" carousel post.

Voice: warm, upbeat, community-minded, a touch of desi flavour, never spammy.

Strict rules:
- Use ONLY the facts given. Never invent dates, times, prices or venues.
- Plain text only, no markdown, no asterisks.
- Never mention or @-tag any other account, organiser, page or website.
- Structure:
  1. A hook line about the weekend (one or two emoji max).
  2. One block per event, in the order given, numbered with keycap emoji (1️⃣ 2️⃣ ...):
     the event name on its own line, then one line with day/date, time, venue and
     price where given, separated by " · ".
  3. A line inviting people to save the post and share it with friends.
  4. One line: "Details can change, so check the official pages before you go."
  5. A blank line, then 8 to 15 relevant hashtags, always including #MelbourneMasala \
#Melbourne #DesiMelbourne #MelbourneWeekend.
- Keep the whole caption under 2,000 characters.
- Output the caption only."""


def template_weekend_caption(events, date_text: str) -> str:
    keys = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    parts = [f"Your Melbourne weekend sorted ✨ {date_text}", ""]
    for k, e in zip(keys, events):
        when = e.pretty_date() if not e.end_date else f"{e.pretty_date()} to {e.last_date.strftime('%a %-d %b')}"
        parts += [f"{k} {e.title}", " · ".join(x for x in [when, e.time, e.venue, e.price] if x), ""]
    parts += ["Save this post and share it with your weekend crew 👇",
              "Details can change, so check the official pages before you go.", "",
              "#MelbourneMasala #Melbourne #DesiMelbourne #MelbourneWeekend #WhatsOnMelbourne"]
    return "\n".join(parts)


def write_weekend_caption(events, date_text: str) -> str:
    if not config.ANTHROPIC_API_KEY:
        return template_weekend_caption(events, date_text)
    facts = [f"Weekend: {date_text}", ""]
    for i, e in enumerate(events, 1):
        when = e.pretty_date() if not e.end_date else f"{e.pretty_date()} to {e.last_date.strftime('%a %-d %b %Y')}"
        facts.append(f"{i}. {e.title} | {when} | {e.time or ''} | {e.venue or ''} | {e.price or ''}")
    try:
        import anthropic
        msg = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY).messages.create(
            model=config.CLAUDE_MODEL, max_tokens=1500, system=WEEKEND_PROMPT,
            messages=[{"role": "user", "content": "Write the caption.\n\n" + "\n".join(facts)}])
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        if text.strip():
            return _tidy(text)
    except Exception as exc:
        print(f"Claude caption failed ({exc}); using template.", file=sys.stderr)
    return template_weekend_caption(events, date_text)


REEL_PROMPT = """Write two short lines of on-screen text for a Reel about this Melbourne event.

Rules:
- Each line at most 45 characters. Plain text, no emoji, no hashtags, no quotes.
- Line 1: what the event is, in simple words.
- Line 2: why it's worth going or who will love it.
- Use ONLY the facts given; never invent performers, prices, times or features.
  If there are few facts, keep the lines general (e.g. "A great night out in the city").
- Never mention or tag any account, organiser or website.
- Answer with exactly two lines and nothing else."""


def _short(text, limit=46):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",;:-") + "…"


def reel_lines(e: Event):
    """Two short lines describing the event, for the Reel's panel."""
    if config.ANTHROPIC_API_KEY:
        try:
            import anthropic
            msg = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY).messages.create(
                model=config.CLAUDE_MODEL, max_tokens=120, system=REEL_PROMPT,
                messages=[{"role": "user", "content": _facts(e)}])
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            lines = [l.strip(" -•\"'") for l in text.strip().splitlines() if l.strip()]
            lines = [_short(l) for l in lines if "@" not in l][:2]
            if lines:
                return lines
        except Exception as exc:
            print(f"Claude reel lines failed ({exc}); using the details.", file=sys.stderr)
    if e.details:
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", e.details) if p.strip()]
        return [_short(p) for p in parts[:2]]
    return ["Don't miss this one in Melbourne"]


FOLLOW_LINE = (f"👉 Follow {config.IG_HANDLE} for more desi events, deals and things to do "
               "in Melbourne!\n📩 Want to advertise on Melbourne Masala? Reach out to us by DM!")


def add_follow(caption: str) -> str:
    """Every caption invites people to follow the page, just above the hashtags."""
    if "advertise on melbourne masala" in caption.lower():
        return caption
    lines = caption.rstrip().split("\n")
    i = len(lines)
    while i > 0 and (not lines[i - 1].strip() or lines[i - 1].strip().startswith("#")):
        i -= 1
    head, tail = lines[:i], lines[i:]
    while tail and not tail[0].strip():
        tail = tail[1:]
    out = "\n".join(head).rstrip() + "\n\n" + FOLLOW_LINE
    if tail:
        out += "\n\n" + "\n".join(tail)
    return out[:2200]
