"""Automatic safety alerts for Melbourne: extreme heat and Total Fire Bans.

Runs at the start of every posting run:
- morning run: an alert for TODAY if it is dangerous;
- evening run (after 3pm): a heads-up for TOMORROW if it will be dangerous.

Dangerous = forecast top of HEAT_ALERT_C (default 36) or more in Melbourne, or a
Total Fire Ban / Extreme or Catastrophic fire danger in the CFA Central district
(which covers Melbourne).

Facts come from the forecast (Open-Meteo) and the CFA's official Total Fire Ban &
Fire Danger Rating feed. The advice comes from Victoria's Department of Health
(Better Health Channel) and the CFA. The alert is added to events.csv as a
"Community notice" with approved = now (or no, if ALERTS_AUTO is "no")."""
import html
import json
import re
import sys
from datetime import datetime, timedelta

import requests

from . import config
from .events import Event, load_all_events, load_events, save_events, today_melbourne

FORECAST = ("https://api.open-meteo.com/v1/forecast?latitude=-37.8136&longitude=144.9631"
            "&daily=temperature_2m_max,apparent_temperature_max,temperature_2m_min,uv_index_max,"
            "precipitation_probability_max&timezone=Australia%2FMelbourne&forecast_days=3")
CFA_FEED = "https://www.cfa.vic.gov.au/cfa/rssfeed/tfbfdrforecast_rss.xml"

GUIDELINES = """Official advice to choose from (Victorian Department of Health / Better Health
Channel, CFA). Use only what fits the day:
HEAT
- Keep drinking water, even before you feel thirsty, especially outdoors or when active.
- Take a full water bottle whenever you leave home.
- If your doctor limits your fluids, ask them how much to drink in hot weather.
- Stay cool: air conditioning or a fan, light loose clothing, cool showers, wet skin with a
  spray bottle or damp cloth.
- Close blinds and curtains to keep heat out; spend time in cool places like shopping
  centres or public libraries.
- Plan ahead: do errands and exercise in the coolest part of the day; avoid hard exercise
  and the sun in the afternoon; stock up on food and medicines before the heat.
- Check in on people most at risk: older people (elderly parents and grandparents), babies
  and young children, pregnant and breastfeeding women, people who are unwell or live alone.
- Never leave children, older people or pets in a parked car.
- Give pets shade and plenty of water.
- Keep meat, dairy and leftovers in the fridge.
- Signs of heat illness: dizziness, headache, nausea, cramps, heavy sweating or confusion.
  Move to a cool place, rest, sip water. Heatstroke is an emergency: call 000.
FIRE
- Total Fire Ban: no fire may be lit or kept burning in the open air from 12:01am to 11:59pm.
  Breaking it is a serious offence.
- Check the CFA "Can I or can't I?" rules before using a barbecue, welding, grinding or
  mowing; many of these are restricted on a Total Fire Ban day.
- If you live in or travel to the bush or grassland, know your bushfire plan; on Extreme or
  Catastrophic days, leaving early is the safest option.
- Keep the VicEmergency app on and follow warnings.
CONTACTS (always include)
- VicEmergency app or hotline 1800 226 226
- NURSE-ON-CALL 1300 60 60 24 (24/7 health advice)
- Emergency: 000"""

CAPTION_RULES = f"""You write a short public-safety Instagram caption for Melbourne Masala
({config.IG_HANDLE}), a page for Melbourne's Indian community.

Voice: calm, caring and clear, like a responsible community page. One warm desi touch is
fine ("yaar", "please share with your family WhatsApp group"), no hype, no jokes.

Structure:
1. First line: a clear alert, e.g. "Extreme heat alert for Melbourne today" (one emoji max).
2. Two short sentences with the facts given: the forecast top, the day, and any Total Fire
   Ban or fire danger rating and its hours. Use ONLY the facts given. Never invent numbers.
3. "Stay safe:" then 5 to 7 tips, one per line, each starting with an emoji, chosen from the
   official advice. Always include water, staying cool, checking on elders/kids, and (on a
   fire ban day) the open-air fire rule.
4. The contacts block, one per line.
5. "Please share with your family, especially elders 🙏"
6. A blank line, then 8 to 12 hashtags including #MelbourneMasala #Melbourne #DesiMelbourne
   #StaySafe, plus #Heatwave and/or #TotalFireBan when relevant.
Plain text only, under 1,400 characters, output the caption only.

{GUIDELINES}"""

CFA_PROMPT = """Below is the CFA (Victoria) Total Fire Ban and Fire Danger Rating feed.
For each of these dates: {dates}, say whether the Central fire district (which includes
Melbourne) has a Total Fire Ban, its Fire Danger Rating, and which districts have a Total
Fire Ban. Use only what the feed says; use null if a date is not in the feed.
Answer with ONLY JSON like:
{{"YYYY-MM-DD": {{"central_tfb": true, "central_rating": "Extreme", "tfb_districts": ["Central", "Mallee"]}}}}

FEED:
{feed}"""


def _forecast():
    r = requests.get(FORECAST, timeout=30)
    r.raise_for_status()
    d = r.json()["daily"]
    out = {}
    for i, day in enumerate(d["time"]):
        out[day] = {k: d[k][i] for k in d if k != "time"}
    return out


def _claude(system, user, max_tokens=900):
    import anthropic
    msg = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY).messages.create(
        model=config.CLAUDE_MODEL, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": user}])
    return "".join(getattr(b, "text", "") for b in msg.content).strip()


def _fire(dates):
    """{date: {"central_tfb": bool, "central_rating": str, "tfb_districts": [...]}} from the CFA."""
    try:
        r = requests.get(CFA_FEED, timeout=30, headers={"User-Agent": "Mozilla/5.0 MelbourneMasala"})
        r.raise_for_status()
        text = html.unescape(re.sub(r"<[^>]+>", " ", r.text))
        text = re.sub(r"\s+", " ", text)[:12000]
    except Exception as exc:
        print(f"  CFA feed could not be read: {exc}", file=sys.stderr)
        return {}
    try:
        reply = _claude("You read official fire feeds precisely.",
                        CFA_PROMPT.format(dates=", ".join(dates), feed=text))
        m = re.search(r"\{.*\}", reply, re.S)
        return json.loads(m.group(0)) if m else {}
    except Exception as exc:
        print(f"  could not read the CFA feed with Claude: {exc}", file=sys.stderr)
        # simple fallback: a ban that names Central
        found = {}
        for d in dates:
            pretty = datetime.strptime(d, "%Y-%m-%d").strftime("%-d %B")
            if pretty.lower() in text.lower() and re.search(r"central[^.]{0,80}total fire ban|total fire ban[^.]{0,200}central", text, re.I):
                found[d] = {"central_tfb": True, "central_rating": "", "tfb_districts": ["Central"]}
        return found


def _facts(day, label, wx, fire):
    lines = [f"Day: {label} ({datetime.strptime(day, '%Y-%m-%d').strftime('%A %-d %B')})"]
    if wx:
        lines.append(f"Melbourne forecast top: {round(wx['temperature_2m_max'])}°C "
                     f"(feels like up to {round(wx['apparent_temperature_max'])}°C), "
                     f"overnight low {round(wx['temperature_2m_min'])}°C, UV index up to "
                     f"{round(wx['uv_index_max'])}")
    if fire.get("central_tfb"):
        others = [x for x in fire.get("tfb_districts") or [] if x.lower() != "central"]
        lines.append("Total Fire Ban in the Central district (includes Melbourne), 12:01am to 11:59pm"
                     + (f"; also in {', '.join(others)}" if others else ""))
    if fire.get("central_rating"):
        lines.append(f"Fire Danger Rating, Central district: {fire['central_rating']}")
    return "\n".join(lines)


def _template(title, facts):
    return (f"⚠️ {title}\n\n{facts}\n\nStay safe:\n💧 Keep drinking water, even before you feel thirsty\n"
            "🏠 Stay cool indoors in the afternoon, with air con or a fan\n"
            "👵 Check on elderly parents, neighbours and anyone living alone\n"
            "🚗 Never leave children or pets in a parked car\n"
            "🔥 On Total Fire Ban days, no fires in the open air\n\n"
            "📲 VicEmergency app or 1800 226 226\n🩺 NURSE-ON-CALL 1300 60 60 24\n🚨 Emergency: 000\n\n"
            "Please share with your family, especially elders 🙏\n\n"
            "#MelbourneMasala #Melbourne #DesiMelbourne #StaySafe #Heatwave #TotalFireBan")


def check(now=None):
    """Add today's or tomorrow's safety alert to events.csv when needed. Returns the Event or None."""
    if not config.ALERTS:
        return None
    now = now or datetime.now(config.TZ)
    today = now.date()
    evening = now.hour >= 15
    day = today + timedelta(days=1) if evening else today
    key = day.isoformat()
    known = {e.id for e in load_all_events()}
    if f"alert-{key}" in known or f"alert-heads-up-{key}" in known:
        return None
    try:
        wx = _forecast().get(key)
    except Exception as exc:
        print(f"  forecast could not be read: {exc}", file=sys.stderr)
        wx = None
    fire = _fire([key]).get(key) or {}
    hot = bool(wx) and wx["temperature_2m_max"] >= config.HEAT_ALERT_C
    rating = (fire.get("central_rating") or "").lower()
    ban = bool(fire.get("central_tfb")) or rating in ("extreme", "catastrophic")
    if not (hot or ban):
        print(f"Safety alert: none needed for {key}"
              + (f" (top {round(wx['temperature_2m_max'])}°C)" if wx else ""))
        return None

    when = "tomorrow" if evening else "today"
    top = f"{round(wx['temperature_2m_max'])}°C" if wx else ""
    if hot and ban:
        title = f"Extreme heat & Total Fire Ban {when}" if fire.get("central_tfb") else f"Extreme heat & fire danger {when}"
    elif hot:
        title = f"Extreme heat alert: {top} {when}"
    else:
        title = f"Total Fire Ban {when}" if fire.get("central_tfb") else f"{fire.get('central_rating')} fire danger {when}"
    if evening:
        title = "Heads-up: " + title
    facts = _facts(key, when, wx, fire)
    try:
        caption = _claude(CAPTION_RULES, f"Write the caption.\n\n{facts}", max_tokens=1200)
        if len(caption) < 200:
            raise ValueError("caption too short")
    except Exception as exc:
        print(f"  using the simple alert caption ({exc})", file=sys.stderr)
        caption = _template(title, facts)

    e = Event(id=f"alert-heads-up-{key}" if evening else f"alert-{key}",
              approved="now" if config.ALERTS_AUTO else "no", category="info",
              title=title, date=key, time="All day", venue="Melbourne & Victoria",
              price=(f"Up to {top}" if top and hot else ""),
              details=("Picture idea: a very hot, sunny Melbourne summer day, people keeping cool "
                       "in the shade by the water with water bottles; no flames, no smoke."),
              format="photo", caption=caption, source="auto:safety-alert")
    save_events(load_events() + [e])
    print(f"Safety alert added: {title} ({'posting now' if config.ALERTS_AUTO else 'waiting for approval'})")
    return e
