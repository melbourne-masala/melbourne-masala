"""AI background pictures from OpenAI, written from each post's own content.

1. Claude reads the event (title, category, venue, details, date) and writes a scene
   description: a recognisable Melbourne place that fits the event, the season and
   time of day, the right mood (Bollywood party, temple festival, cricket...), with a
   soft pastel sky in the top part for our headline, and no text or logos.
2. OpenAI's image model paints it (portrait, photorealistic).
3. The picture is saved in docs/ai/, so a preview run and the real post (and the
   weekend carousel) all reuse the same picture: you only pay once per event.

Every post made from an AI picture carries the IPTC "AI-generated" marker that
Instagram reads, so it gets Instagram's AI label (their rules require it for
realistic AI pictures; unlabelled ones stop being recommended)."""
import base64
import io
import json
import sys
from datetime import date, datetime
from pathlib import Path

import requests
from PIL import Image

from . import config
from .events import Event

AI_DIR = config.ROOT / "docs" / "ai"
API = "https://api.openai.com/v1/images/generations"

SCENE_RULES = """You write prompts for an AI image model. The picture is the background of
an Instagram post for Melbourne Masala, a page about what's on in Melbourne, Australia,
run by the Indian community and followed by Melburnians of every background. Our headline, date ribbon and an info strip are added on top
afterwards, so the picture itself must contain NO text.

Write ONE prompt (90-150 words) for a photorealistic, portrait (4:5) photo that:
- is clearly Melbourne: show a real, recognisable Melbourne place that fits the event
  (the venue itself if it is well known, otherwise its area or a fitting Melbourne
  landmark: e.g. Docklands waterfront, Southbank and the Yarra at night, Flinders
  Street Station, Federation Square, the MCG, Royal Botanic Gardens, a suburban
  Hindu temple, Brighton bathing boxes). Describe the landmark accurately.
- matches the event's mood: e.g. Bollywood party = festive lights, people dancing in
  colourful Indian outfits; temple event = diyas, marigold garlands, devotees;
  comedy = warm theatre or laneway evening; cricket/AFL = stadium buzz.
- matches the date: Melbourne seasons are reversed (Dec-Feb summer, long golden
  evenings; Jun-Aug winter). Christmas/New Year/Diwali/Holi touches only when they fit.
- is bright, cheerful and inviting, with vivid, rich colours: a sunny blue sky with a few
  soft clouds for daytime events, glowing festive lights for evening ones. Add fresh colour,
  such as flowers, trees in bloom, bunting or lanterns, where it suits the place.
- keeps the TOP 35% as open sky or a simple backdrop (a headline panel covers it), puts the
  main scene in the MIDDLE, and keeps the BOTTOM 20% simple (path, grass, floor), because
  coloured labels cover it.
- where people fit, shows modern multicultural Melbourne: a natural mix of Aussies and
  people of many backgrounds enjoying it together. Name the mix in the prompt, e.g. white
  Australian, Indian and South Asian, East and South-East Asian, African, Middle Eastern
  and Pacific Islander people, of different ages, as friends, couples and families, all
  treated as equals. No one group makes up more than about a third of the people. Vary who
  is in front from one picture to the next.
- dresses people in everyday Melbourne clothes that suit the season and the event (summer
  dresses, shorts, T-shirts, jackets, team colours). Saris, kurtas, lehengas and turbans
  belong only in Indian cultural events (Bollywood, bhangra, garba, Diwali, Holi, temple).
  For those, many guests are Indian, and friends from other backgrounds join in.
- shows people only from behind or at a distance, no recognisable faces, no celebrities or
  performers by name, no brand names.
- for a transport or traffic notice: shows the road, bridge, station, train or tram clearly
  and calmly, with queues of traffic or orange cones if they fit; no accident, no
  emergency, no distress, and few or no people.
- ends with: "No text, no letters, no logos, no signs with words, no watermarks."

Reply with the prompt only."""


DEAL_RULES = """You are the art director for Melbourne Masala, an Instagram page for Melbourne's
Indian community. Write ONE prompt (80-140 words) for an AI image model. The picture is the
background of a SALE or OFFER slide; our headline, dates and offer badge go on top later.

The picture must tell someone scrolling past WHAT IS ON SALE within one second:
- The products are the hero: large, sharp, abundant and beautifully styled in the middle of
  the frame. Work out the products from the facts, e.g. furniture = a styled sofa, armchair,
  mirror and rug; pots and plants = glazed pots and lush greenery; linen = stacked folded
  sheets, towels and a made bed; fashion and footwear = colourful racks and rows of shoes;
  beauty and bags = unbranded cosmetics, brushes and handbags; homeware = cookware, plates
  and glassware; restaurant offer = the dish itself; flights = a plane window view.
- Show only product types named in the facts. If the facts are vague, keep to the general type.
- Style: premium retail campaign photography, photorealistic, crisp, rich colour.
- NO city skyline, river, landmark, temple or party. A sale is about the products.
- Festive touches (ribbons, baubles, gift boxes) only as small accents and only around Christmas.
- Portrait. Top 35% is a clean, plain, light backdrop for the headline. Products fill the middle.
  The bottom 20% is simple (table top or floor), because an info bar covers it.
- No people, or only hands or a shopper from behind. No price tags, brand names or packaging text.
- If earlier pictures are listed, make this one clearly different: another backdrop colour,
  camera angle, setting and arrangement, even for the same kind of product.
- Ends with: "No text, no letters, no numbers, no logos, no price tags, no watermarks."
Reply with the prompt only."""

RECENT_SHOWN = 10
MIN_PROMPT = 200   # shorter than this = cut off
# Always added by the code, so it can never be lost from the prompt.
NO_TEXT = ("IMPORTANT: the picture contains no signs, banners, posters or labels, and no words, "
           "letters, numbers, prices, percentages, logos or watermarks anywhere.")


def _recent_scenes():
    """Openings of the latest picture prompts, so the next picture looks different."""
    rows = []
    for f in AI_DIR.glob("*.json"):
        try:
            d = json.loads(f.read_text())
            rows.append((d.get("made", ""), d.get("prompt", "")[:260]))
        except (OSError, ValueError):
            continue
    rows.sort()
    return [t for _, t in rows[-RECENT_SHOWN:] if t]


def _season(d: date | None) -> str:
    if not d:
        return ""
    return {12: "summer", 1: "summer", 2: "summer", 3: "autumn", 4: "autumn", 5: "autumn",
            6: "winter", 7: "winter", 8: "winter"}.get(d.month, "spring")


def scene_prompt(e: Event) -> str:
    """Claude writes the picture prompt from the post's content."""
    facts = "\n".join(f"{k}: {v}" for k, v in [
        ("Event", e.title), ("Category", e.category), ("Venue", e.venue),
        ("Date", f"{e.date} ({e.event_date.strftime('%A %-d %B %Y')}, Melbourne {_season(e.event_date)})"
         if e.event_date else ""),
        ("Time", e.time), ("Offer", e.price if e.category == "deal" else ""),
        ("Details", e.details)] if v)
    recent = _recent_scenes()
    if recent:
        facts += "\n\nEarlier pictures (make this one clearly different):\n" + "\n".join(f"- {t}" for t in recent)
    try:
        import anthropic
        msg = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY).messages.create(
            model=config.CLAUDE_MODEL, max_tokens=3000,
            system=DEAL_RULES if e.category == "deal" else SCENE_RULES,
            messages=[{"role": "user", "content": facts}])
        text = "".join(getattr(b, "text", "") for b in msg.content).strip()
        if len(text) > MIN_PROMPT and getattr(msg, "stop_reason", "") != "max_tokens":
            return text + "\n\n" + NO_TEXT
        raise ValueError("the description was cut off")
    except Exception as exc:
        print(f"  could not write the AI picture prompt with Claude ({exc}); using a simple one",
              file=sys.stderr)
    if e.category == "deal":
        return (f"Premium retail campaign photograph, photorealistic, portrait. The products on sale are "
                f"the hero, large and beautifully styled in the middle of the frame: {e.title}. "
                "Clean plain light backdrop in the top 35%, simple surface in the bottom 20%. No city "
                "skyline, no people. No text, no letters, no numbers, no logos, no price tags, no watermarks.")
    place = e.venue.split(",")[-1].strip() if e.venue else "Melbourne city"
    return (f"Photorealistic portrait photo in Melbourne, Australia, near {place}, "
            f"for: {e.title}. Warm golden-hour light, cheerful and colourful, a natural mix of "
            "Melburnians of many backgrounds (white Australian, Indian, East Asian, African, Middle "
            "Eastern) in everyday clothes, seen from behind at a distance, soft glowing pastel lavender and peach sky filling the "
            "top 40% of the frame, main scene in the lower 60%. No text, no letters, no logos, "
            "no signs with words, no watermarks.")


def generate(prompt: str) -> Image.Image:
    r = requests.post(
        API,
        headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}", "Content-Type": "application/json"},
        json={"model": config.OPENAI_IMAGE_MODEL, "prompt": prompt, "n": 1,
              "size": "1024x1536", "quality": config.OPENAI_IMAGE_QUALITY,
              "output_format": "jpeg"},
        timeout=300)
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", r.text[:300])
        except ValueError:
            msg = r.text[:300]
        raise RuntimeError(f"OpenAI image error {r.status_code}: {msg}")
    b64 = r.json()["data"][0]["b64_json"]
    return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")


def _shows_offer(img: Image.Image) -> bool:
    """True if the picture has painted-in numbers, prices or offers, which could contradict
    the real offer. If the check itself fails, the picture is accepted."""
    try:
        import anthropic
        small = img.copy()
        small.thumbnail((1000, 1000))
        buf = io.BytesIO()
        small.convert("RGB").save(buf, "JPEG", quality=85)
        msg = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY).messages.create(
            model=config.CLAUDE_MODEL, max_tokens=1000,
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.b64encode(buf.getvalue()).decode()}},
                {"type": "text", "text": "Is there any readable price, percentage, number or discount "
                                         "offer in this picture? Answer only YES or NO."}]}])
        answer = "".join(getattr(b, "text", "") for b in msg.content).strip().upper()
        return answer.startswith("YES")
    except Exception as exc:
        print(f"  could not check the picture for numbers: {exc}", file=sys.stderr)
        return False


def _cut_off(path: Path) -> bool:
    """A saved picture whose description was cut off (it can contain made-up signs)."""
    try:
        return len(json.loads(path.with_suffix(".json").read_text()).get("prompt", "")) < MIN_PROMPT
    except (OSError, ValueError):
        return False


def _key(e: Event) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in (e.id or e.title))[:80]


def cached_file(e: Event) -> Path:
    return AI_DIR / f"{_key(e)}.jpg"


def ai_background(e: Event):
    """(image, credit) from OpenAI, reusing a picture already made for this event."""
    path = cached_file(e)
    if path.exists() and not (e.category == "deal" and _cut_off(path)):
        print(f"  AI picture: reusing {path.relative_to(config.ROOT)}")
        img = Image.open(path).convert("RGB")
    else:
        prompt = scene_prompt(e)
        print(f"  AI picture prompt: {prompt}")
        img = generate(prompt)
        if e.category == "deal" and _shows_offer(img):
            print("  the picture has a made-up price or offer in it: making another one")
            img = generate(prompt)
            if _shows_offer(img):
                raise RuntimeError("the AI picture kept showing a made-up price or offer")
        AI_DIR.mkdir(parents=True, exist_ok=True)
        img.save(path, "JPEG", quality=93)
        path.with_suffix(".json").write_text(json.dumps(
            {"event": e.title, "model": config.OPENAI_IMAGE_MODEL, "prompt": prompt,
             "made": datetime.now(config.TZ).isoformat(timespec="seconds")}, indent=2))
        print(f"  AI picture saved: {path.relative_to(config.ROOT)}")
    img.info["ai"] = True
    return img, {"id": f"ai-{_key(e)}", "name": "AI", "url": "", "site": "OpenAI", "ai": True}


def ai_files(e: Event):
    """The saved picture and prompt for this event (to commit them)."""
    p = cached_file(e)
    return [f for f in (p, p.with_suffix(".json")) if f.exists()]


# IPTC "made with AI" marker (XMP), which Instagram reads to add its AI label.
_XMP = """<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"
 Iptc4xmpExt:DigitalSourceType="http://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia"/>
</rdf:RDF></x:xmpmeta><?xpacket end="w"?>"""


def mark_ai(path: Path):
    """Re-save a finished JPEG with the IPTC AI-generated marker."""
    try:
        img = Image.open(path)
        img.load()
        img.convert("RGB").save(path, "JPEG", quality=92, xmp=_XMP.encode("utf-8"))
    except Exception as exc:
        print(f"  could not add the AI marker to {path.name}: {exc}", file=sys.stderr)
