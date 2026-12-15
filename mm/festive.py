"""The 'festive' Melbourne Masala look: a warm, colourful real Melbourne photo, a soft
cream haze at the top with an elegant maroon serif headline, a maroon date ribbon,
and a cream info panel with small icons. Used for single posts and the weekend
carousel (cover, picks list, one slide per event)."""
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from . import config
from .bold import date_line
from .events import Event
from .poster import _cover, _wrap

W, H = 1080, 1350
M = 60
CREAM = (255, 246, 234)
PANEL = (255, 249, 241)
MAROON = (122, 28, 42)
DEEP = (92, 16, 30)
GOLD = (201, 150, 62)
SAFFRON = (232, 137, 26)
INK = (74, 22, 30)
FONTS = config.FONTS_DIR

CATEGORY_KICKER = {
    "indian_music": "Desi music", "comedy": "Comedy night", "temple": "Temple & culture",
    "festival": "Festival", "cricket": "Cricket", "afl": "Footy", "deal": "Deal alert",
    "welcome": "Melbourne Masala", "other": "What's on",
}


# --- fonts --------------------------------------------------------------------

def serif(size, weight=700, italic=True):
    f = ImageFont.truetype(str(FONTS / ("PlayfairDisplay-Italic.ttf" if italic else "PlayfairDisplay.ttf")), size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def sans(size, weight="SemiBold"):
    return ImageFont.truetype(str(FONTS / f"Poppins-{weight}.ttf"), size)


# --- photo --------------------------------------------------------------------

def warm(photo: Image.Image) -> Image.Image:
    """Brighter, warmer, more colourful: the festive look, from a real photo."""
    p = photo.convert("RGB")
    p = ImageEnhance.Color(p).enhance(1.28)
    p = ImageEnhance.Contrast(p).enhance(1.06)
    p = ImageEnhance.Brightness(p).enhance(1.05)
    a = np.asarray(p).astype(np.int16)
    a[..., 0] += 10   # a touch warmer
    a[..., 2] -= 8
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def colourfulness(img: Image.Image) -> float:
    """Hasler & Süsstrunk colourfulness, used to prefer vivid photos."""
    a = np.asarray(img.convert("RGB").resize((160, 200))).astype(np.float32)
    rg = a[..., 0] - a[..., 1]
    yb = 0.5 * (a[..., 0] + a[..., 1]) - a[..., 2]
    return float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))


def _haze(img, solid_to, clear_at, strength=0.8):
    ys = np.arange(H, dtype=np.float32)
    a = np.clip((clear_at - ys) / max(1, clear_at - solid_to), 0, 1)
    a = a * a * (3 - 2 * a)
    a = np.where(ys < solid_to, 1.0, a) * strength
    alpha = (np.repeat(a[:, None], W, axis=1) * 255).astype(np.uint8)
    layer = Image.new("RGBA", (W, H), CREAM + (0,))
    layer.putalpha(Image.fromarray(alpha, "L"))
    img.alpha_composite(layer)


# --- icons (drawn at 3x, then scaled down for smooth edges) ---------------------

def icon(kind, size=44, color=MAROON):
    s = size * 3
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = color + (255,)
    w = max(6, s // 14)
    if kind == "calendar":
        d.rounded_rectangle([s * .1, s * .18, s * .9, s * .9], radius=s * .1, outline=c, width=w)
        d.rectangle([s * .1, s * .18, s * .9, s * .36], fill=c)
        for x in (.3, .7):
            d.rounded_rectangle([s * x - w / 2, s * .06, s * x + w / 2, s * .26], radius=w / 2, fill=c)
        for i in range(3):
            for j in range(2):
                cx, cy = s * (.3 + .2 * i), s * (.53 + .2 * j)
                d.ellipse([cx - w * .8, cy - w * .8, cx + w * .8, cy + w * .8], fill=c)
    elif kind == "pin":
        d.ellipse([s * .2, s * .06, s * .8, s * .66], fill=c)
        d.polygon([(s * .26, s * .5), (s * .74, s * .5), (s * .5, s * .95)], fill=c)
        d.ellipse([s * .38, s * .24, s * .62, s * .48], fill=(0, 0, 0, 0))
    elif kind == "ticket":
        d.rounded_rectangle([s * .06, s * .24, s * .94, s * .76], radius=s * .08, fill=c)
        for y in (.5,):
            d.ellipse([-s * .06, s * y - s * .1, s * .14, s * y + s * .1], fill=(0, 0, 0, 0))
            d.ellipse([s * .86, s * y - s * .1, s * 1.06, s * y + s * .1], fill=(0, 0, 0, 0))
        for k in range(4):
            y = s * (.3 + .12 * k)
            d.rectangle([s * .62, y, s * .65, y + s * .06], fill=(0, 0, 0, 0))
    elif kind == "sparkle":
        cx = cy = s / 2

        def star(cx, cy, r, t):
            pts = []
            for i in range(8):
                ang = math.pi / 4 * i - math.pi / 2
                rr = r if i % 2 == 0 else r * t
                pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
            d.polygon(pts, fill=c)
        star(cx, cy, s * .46, .22)
        star(s * .82, s * .2, s * .13, .3)
    elif kind == "music":
        d.ellipse([s * .1, s * .62, s * .42, s * .9], fill=c)
        d.ellipse([s * .55, s * .52, s * .87, s * .8], fill=c)
        d.rectangle([s * .35, s * .14, s * .42, s * .76], fill=c)
        d.rectangle([s * .8, s * .06, s * .87, s * .66], fill=c)
        d.polygon([(s * .35, s * .14), (s * .87, s * .04), (s * .87, s * .2), (s * .35, s * .3)], fill=c)
    elif kind == "mic":
        d.rounded_rectangle([s * .34, s * .05, s * .66, s * .58], radius=s * .16, fill=c)
        d.arc([s * .2, s * .25, s * .8, s * .74], 0, 180, fill=c, width=w)
        d.rectangle([s * .47, s * .72, s * .53, s * .9], fill=c)
        d.rounded_rectangle([s * .3, s * .88, s * .7, s * .95], radius=w / 2, fill=c)
    elif kind == "diya":
        d.chord([s * .08, s * .3, s * .92, s * .95], 0, 180, fill=c)
        d.ellipse([s * .4, s * .08, s * .6, s * .5], fill=SAFFRON + (255,))
        d.ellipse([s * .45, s * .26, s * .55, s * .48], fill=(255, 215, 120, 255))
    elif kind == "ball":
        d.ellipse([s * .1, s * .1, s * .9, s * .9], outline=c, width=w)
        d.arc([s * -.2, s * .1, s * .5, s * .9], -40, 40, fill=c, width=w // 2 + 2)
        d.arc([s * .5, s * .1, s * 1.2, s * .9], 140, 220, fill=c, width=w // 2 + 2)
    elif kind == "tag":
        d.polygon([(s * .1, s * .3), (s * .55, s * .3), (s * .92, s * .5), (s * .55, s * .7),
                   (s * .1, s * .7)], fill=c)
        d.ellipse([s * .58, s * .45, s * .68, s * .55], fill=(0, 0, 0, 0))
    else:  # star
        pts = []
        for i in range(10):
            ang = math.pi / 5 * i - math.pi / 2
            rr = s * .46 if i % 2 == 0 else s * .19
            pts.append((s / 2 + rr * math.cos(ang), s / 2 + rr * math.sin(ang)))
        d.polygon(pts, fill=c)
    return im.resize((size, size), Image.LANCZOS)


CATEGORY_ICON = {"indian_music": "music", "comedy": "mic", "temple": "diya", "festival": "sparkle",
                 "cricket": "ball", "afl": "ball", "deal": "tag", "welcome": "star", "other": "star"}


# --- building blocks ----------------------------------------------------------

def _glow_text(img, xy, text, font, fill, glow=(255, 248, 238), radius=7, anchor="la"):
    """Text with a soft cream glow behind it, so it reads on any photo."""
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).text(xy, text, font=font, fill=255, anchor=anchor)
    halo = mask.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(radius))
    layer = Image.new("RGBA", (W, H), glow + (0,))
    layer.putalpha(halo.point(lambda v: int(min(255, v * 1.3))))
    img.alpha_composite(layer)
    ImageDraw.Draw(img).text(xy, text, font=font, fill=fill, anchor=anchor)


def _brand(img, counter=""):
    d = ImageDraw.Draw(img)
    f = serif(50, 800)
    text = "Melbourne Masala"
    tw = d.textlength(text, font=f)
    x = (W - tw) / 2 + 26
    # small saffron dot-ring mark before the name
    cx, cy = x - 44, 66
    for i in range(12):
        a = math.radians(i * 30)
        px, py = cx + 18 * math.cos(a), cy + 18 * math.sin(a)
        d.ellipse([px - 3.4, py - 3.4, px + 3.4, py + 3.4], fill=SAFFRON)
    d.ellipse([cx - 6.5, cy - 6.5, cx + 6.5, cy + 6.5], fill=SAFFRON)
    _glow_text(img, (x, 34), text, f, MAROON)
    d = ImageDraw.Draw(img)
    d.line([(W / 2 - 120, 108), (W / 2 + 120, 108)], fill=GOLD, width=3)
    if counter:
        cf = sans(30)
        cw = d.textlength(counter, font=cf)
        d.rounded_rectangle([W - M - cw - 36, 34, W - M, 88], radius=27, fill=MAROON)
        d.text((W - M - cw - 18, 41), counter, font=cf, fill=CREAM)


def _pill(img, cy, text, font=None):
    """Cream pill with a gold border, centred, holding a short italic label."""
    font = font or serif(40, 600)
    d = ImageDraw.Draw(img)
    tw = d.textlength(text, font=font)
    w = tw + 120
    x0 = (W - w) / 2
    d.rounded_rectangle([x0, cy - 36, x0 + w, cy + 36], radius=36, fill=PANEL, outline=GOLD, width=3)
    for sx in (x0 + 34, x0 + w - 34):  # tiny gold diamonds
        d.polygon([(sx, cy - 8), (sx + 8, cy), (sx, cy + 8), (sx - 8, cy)], fill=GOLD)
    d.text((W / 2, cy + 2), text, font=font, fill=INK, anchor="mm")


def _ribbon(img, cy, text, with_icon=True):
    """Maroon banner with notched ends and a gold edge."""
    d = ImageDraw.Draw(img)
    f = sans(38)
    tw = d.textlength(text, font=f)
    iw = 56 if with_icon else 0
    w = tw + iw + 110
    x0, x1 = (W - w) / 2, (W + w) / 2
    h = 46
    notch = 26
    shape = [(x0 - notch, cy - h), (x1 + notch, cy - h), (x1, cy), (x1 + notch, cy + h),
             (x0 - notch, cy + h), (x0, cy)]
    d.polygon(shape, fill=MAROON, outline=GOLD)
    d.line(shape + [shape[0]], fill=GOLD, width=3)
    tx = (W - tw - iw) / 2 + iw
    if with_icon:
        img.alpha_composite(icon("calendar", 40, CREAM), (int(tx - iw), int(cy - 21)))
    d.text((tx, cy + 1), text, font=f, fill=CREAM, anchor="lm")


def _headline(img, y, text, max_lines=3, start=104, smallest=58, max_h=360):
    d = ImageDraw.Draw(img)
    for size in range(start, smallest - 1, -4):
        f = serif(size, 800)
        lines = _wrap(d, text, f, W - 2 * M - 20)
        if len(lines) <= max_lines and len(lines) * size * 1.06 <= max_h:
            break
    lh = int(f.size * 1.06)
    for i, line in enumerate(lines[:max_lines]):
        _glow_text(img, (W / 2, y + i * lh), line, f, MAROON, anchor="ma")
    return y + len(lines[:max_lines]) * lh


def _panel(img, rows, footer, bottom=H - 56):
    """Cream info panel: rows of (icon, text, font); a follow line at the foot."""
    d = ImageDraw.Draw(img)
    inner = W - 2 * M - 2 * 44 - 70
    laid = []
    for kind, text, font in rows:
        lines = _wrap(d, text, font, inner)[:2]
        laid.append((kind, lines, font))
    row_h = [len(ls) * int(f.size * 1.32) + 26 for _, ls, f in laid]
    foot_f = sans(30)
    h = 36 + sum(row_h) + (len(rows) - 1) * 6 + 30 + 46 + 30
    top = bottom - h
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.rounded_rectangle([M, top, W - M, bottom], radius=40, fill=PANEL + (240,), outline=GOLD + (255,), width=3)
    img.alpha_composite(layer)
    d = ImageDraw.Draw(img)
    y = top + 36
    for i, ((kind, lines, font), rh) in enumerate(zip(laid, row_h)):
        img.alpha_composite(icon(kind, 46), (M + 40, int(y + 4)))
        ty = y
        for line in lines:
            d.text((M + 40 + 70, ty), line, font=font, fill=INK)
            ty += int(font.size * 1.32)
        y += rh
        if i < len(laid) - 1:
            d.line([(M + 110, y - 10), (W - M - 40, y - 10)], fill=GOLD + (160,), width=2)
            y += 6
    y += 14
    d.line([(W / 2 - 160, y), (W / 2 + 160, y)], fill=GOLD, width=2)
    d.text((W / 2, y + 40), footer, font=foot_f, fill=MAROON, anchor="mm")
    return top


def _credit(img, credit):
    if credit and credit.get("name") and config.SHOW_PHOTO_CREDIT:
        d = ImageDraw.Draw(img)
        t = f"Photo: {credit['name']} / {credit.get('site', 'Pixabay')}"
        f = sans(19, "Regular")
        d.text((W - M - 6, H - 24), t, font=f, fill=(255, 255, 255), anchor="rm",
               stroke_width=2, stroke_fill=(60, 30, 30))


def _base(photo):
    return _cover(warm(photo), W, H).convert("RGBA")


def _when(e: Event) -> str:
    if e.end_date and e.last_date and e.event_date and e.last_date != e.event_date:
        d, l = e.event_date, e.last_date
        span = f"{d.day}–{l.day} {l.strftime('%b')}" if d.month == l.month \
            else f"{d.day} {d.strftime('%b')} – {l.day} {l.strftime('%b')}"
    else:
        span = e.event_date.strftime("%a %-d %b") if e.event_date else ""
    return " · ".join(x for x in [span, e.time if len(e.time) <= 22 else ""] if x)


FOLLOW = f"Follow {config.IG_HANDLE} for more"


# --- slides -------------------------------------------------------------------

def render_event(e: Event, out_path: Path, photo, credit=None, why=None, counter="") -> Path:
    img = _base(photo)
    _haze(img, solid_to=330, clear_at=720)
    _brand(img, counter)
    _pill(img, 178, CATEGORY_KICKER.get(e.category, "What's on"))
    y = _headline(img, 240, e.title or "Melbourne Masala")
    when = _when(e)
    if when:
        _ribbon(img, y + 84, when)
    body = serif(36, 500)
    rows = []
    if e.venue:
        rows.append(("pin", e.venue, body))
    long_time = e.time if len(e.time) > 22 else ""
    if long_time:
        rows.append(("calendar", long_time, body))
    if e.price:
        rows.append(("ticket", e.price, body))
    for w_ in (why or [])[:1]:
        rows.append(("sparkle", w_, body))
    _panel(img, rows or [("sparkle", "See you there!", body)], FOLLOW)
    _credit(img, credit)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


SPICE = {"indian_music": "desi music", "comedy": "comedy", "temple": "temple events",
         "festival": "festivals", "cricket": "cricket", "afl": "footy", "other": "city fun",
         "deal": "deals"}


def render_cover(date_text: str, out_path: Path, photo, events, credit=None, counter="") -> Path:
    img = _base(photo)
    _haze(img, solid_to=380, clear_at=800)
    _brand(img, counter)
    _pill(img, 178, "Weekend Guide")
    y = _headline(img, 236, "This Weekend in Melbourne", max_lines=2, start=110)
    _ribbon(img, y + 86, date_text)
    kinds = []
    for e in events:
        k = SPICE.get(e.category)
        if k and k not in kinds:
            kinds.append(k)
    sub = (", ".join(kinds[:3]) + " & more") if kinds else "Things to do all weekend"
    sub = sub[0].upper() + sub[1:] + "."
    _glow_text(img, (W / 2, y + 172), sub, serif(40, 500), INK, anchor="ma")
    body = serif(38, 600)
    _panel(img, [("sparkle", f"{len(events)} handpicked things to do", body),
                 ("calendar", "Swipe for dates, places & prices", serif(34, 500))], FOLLOW)
    _credit(img, credit)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


def render_list(out_path: Path, photo, events, counter="") -> Path:
    """'This Weekend's Picks': one cream row per event with its icon."""
    img = _base(photo).filter(ImageFilter.GaussianBlur(6))
    _haze(img, solid_to=H, clear_at=H + 1, strength=0.55)
    _brand(img, counter)
    _pill(img, 178, "Weekend Guide")
    y = _headline(img, 236, "This Weekend's Picks", max_lines=1, start=96, max_h=120) + 26
    d = ImageDraw.Draw(img)
    n = len(events)
    avail = H - 170 - y
    row_h = min(118, int(avail / max(1, n)) - 12)
    tf, sf = sans(32 if row_h >= 100 else 28), serif(27 if row_h >= 100 else 24, 500)
    for e in events:
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle([M + 20, y, W - M - 20, y + row_h], radius=row_h // 2.6,
                                                fill=PANEL + (242,), outline=GOLD + (255,), width=3)
        img.alpha_composite(layer)
        d = ImageDraw.Draw(img)
        isz = min(50, row_h - 40)
        img.alpha_composite(icon(CATEGORY_ICON.get(e.category, "star"), isz), (M + 52, int(y + (row_h - isz) / 2)))
        d.line([(M + 120, y + 18), (M + 120, y + row_h - 18)], fill=GOLD, width=2)
        title = e.title
        while d.textlength(title, font=tf) > W - 2 * M - 200 and len(title) > 8:
            title = title[:-2].rstrip() + "…" if not title.endswith("…") else title[:-3].rstrip() + "…"
        sub = " · ".join(x for x in [_when(e).split(" · ")[0], (e.venue or "").split(",")[0]] if x)
        d.text((M + 146, y + row_h * 0.30), title, font=tf, fill=MAROON, anchor="lm")
        d.text((M + 146, y + row_h * 0.70), sub, font=sf, fill=INK, anchor="lm")
        y += row_h + 12
    _ribbon(img, H - 110, "Swipe for the details", with_icon=False)
    ImageDraw.Draw(img).text((W / 2, H - 36), FOLLOW, font=sans(30), fill=MAROON, anchor="mm",
                             stroke_width=3, stroke_fill=PANEL)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path
