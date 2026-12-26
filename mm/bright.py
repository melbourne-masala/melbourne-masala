"""The "bright" design (Dec 2026): bold rounded headline with a brush accent line, paint-stroke
banners, colourful chips, flowers and rangoli corners, over a clear, vivid picture.
The weekend cover also shows the Saturday and Sunday forecast.

Loaded by mm.festive when DESIGN = "bright" (the default); DESIGN = "classic" goes back to the
cream and maroon Yatra One look."""
import math
import random
import sys
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config
from . import festive as F
from .events import Event

W, H = 1080, 1350
NAVY, MAGENTA, GREEN = (20, 28, 70), (184, 28, 72), (22, 88, 48)
CREAM, WHITE = (255, 247, 230), (255, 255, 255)
AMBER, TEAL, PURPLE, BLUE, ORANGE = (196, 122, 24), (24, 128, 120), (116, 40, 140), (34, 82, 150), (222, 112, 40)
# chip colours: (outline and icon, fill)
CHIPS = [(AMBER, (255, 246, 220)), (MAGENTA, (255, 232, 238)), (TEAL, (226, 248, 243)),
         (GREEN, (238, 248, 224)), (PURPLE, (246, 232, 252)), (BLUE, (228, 240, 255))]
S = 3   # artwork is drawn 3x larger, then shrunk, for smooth edges


# --- fonts ---------------------------------------------------------------------
def _font(name, size):
    return ImageFont.truetype(str(F.FONTS / name), size)


def bold(size):
    return _font("LilitaOne-Regular.ttf", size)


def brush_font(size):
    return _font("Knewave-Regular.ttf", size)


def body(size, weight=700):
    f = _font("Baloo2.ttf", size)
    f.set_variation_by_axes([weight])
    return f


# --- artwork -------------------------------------------------------------------
def _stroke(img, box, color, seed=1, rough=46):
    """A paint stroke: solid middle, ragged dry-brush ends."""
    x0, y0, x1, y1 = [int(v) for v in box]
    w, h = (x1 - x0) * 2, (y1 - y0) * 2
    rng = np.random.default_rng(seed)
    r = rough * 2
    mask = np.zeros((h, w), np.uint8)
    def edge():
        slow = np.interp(np.arange(h), np.linspace(0, h, 9), rng.random(9))
        streak = np.repeat(rng.random(h // 5 + 1), 5)[:h]
        return ((slow * .55 + streak * .45) * r).astype(int)
    left, right = edge(), w - edge()
    top = np.interp(np.arange(w), np.linspace(0, w, 14), rng.random(14) * 12)
    bottom = h - np.interp(np.arange(w), np.linspace(0, w, 14), rng.random(14) * 12)
    ys, xs = np.arange(h)[:, None], np.arange(w)[None, :]
    mask[(xs >= left[:, None]) & (xs < right[:, None]) & (ys >= top[None, :]) & (ys < bottom[None, :])] = 255
    for _ in range(max(5, h // 26)):          # dry gaps near both ends
        y = int(rng.integers(6, h - 8))
        n = int(rng.integers(r // 2, int(r * 1.7)))
        t = int(rng.integers(2, 5))
        if rng.random() < .5:
            mask[y:y + t, left[y]:left[y] + n] = 0
        else:
            mask[y:y + t, max(0, right[y] - n):right[y]] = 0
    m = Image.fromarray(mask).resize((x1 - x0, y1 - y0), Image.LANCZOS)
    layer = Image.new("RGBA", m.size, color + (0,))
    layer.putalpha(m)
    img.alpha_composite(layer, (max(0, x0), max(0, y0)))


def _petal(d, cx, cy, ang, length, width, color):
    pts = []
    for i in range(25):
        t = i / 24
        wd = math.sin(math.pi * t ** 1.25) ** .7 * width / 2
        pts.append((t * length, wd))
    pts += [(x, -y) for x, y in reversed(pts)]
    c, s = math.cos(ang), math.sin(ang)
    d.polygon([(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts], fill=color)


@lru_cache(maxsize=8)
def _rangoli(size):
    """Round rangoli / mandala in the page's colours."""
    n = size * S
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = n / 2
    for count, length, width, color, off in (
            (16, .50, .19, CREAM, 0), (16, .475, .15, ORANGE, 0), (16, .43, .085, CREAM, 0),
            (16, .39, .12, TEAL, .5), (12, .335, .16, CREAM, 0), (12, .31, .125, MAGENTA, 0),
            (12, .25, .06, (255, 200, 90), 0), (8, .19, .12, CREAM, .5), (8, .17, .09, PURPLE, .5)):
        for i in range(count):
            _petal(d, c, c, 2 * math.pi * (i + off) / count, length * n, width * n, color + (255,))
    for r, col in ((.07, CREAM), (.052, ORANGE), (.024, CREAM)):
        d.ellipse([c - r * n, c - r * n, c + r * n, c + r * n], fill=col + (255,))
    return im.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=16)
def _flower(size, color, flip=False):
    """Five-petal flower with leaves."""
    n = size * S
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = n * .54, n * .52
    for a, ln in ((2.5, .5), (3.2, .52), (3.9, .46), (1.9, .46), (4.6, .42)):
        _petal(d, cx, cy, a, ln * n, .15 * n, (52, 120, 60, 255))
        d.line([(cx, cy), (cx + math.cos(a) * ln * n * .92, cy + math.sin(a) * ln * n * .92)],
               fill=(120, 176, 104, 255), width=max(1, n // 120))
    dark = tuple(int(v * .82) for v in color)
    for i in range(5):
        a = -math.pi / 2 + 2 * math.pi * i / 5
        _petal(d, cx, cy, a, .35 * n, .29 * n, dark + (255,))
        _petal(d, cx, cy, a, .335 * n, .25 * n, color + (255,))
        d.line([(cx, cy), (cx + math.cos(a) * .2 * n, cy + math.sin(a) * .2 * n)], fill=dark + (255,), width=n // 90)
    d.ellipse([cx - .055 * n] + [cy - .055 * n] + [cx + .055 * n, cy + .055 * n], fill=(255, 205, 80, 255))
    im = im.resize((size, size), Image.LANCZOS)
    return im.transpose(Image.FLIP_LEFT_RIGHT) if flip else im


def _icon(kind, size):
    if kind != "clock":
        return F.icon(kind, size)
    n = size * S
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([n * .06, n * .06, n * .94, n * .94], outline=(0, 0, 0, 255), width=n // 10)
    d.line([(n / 2, n * .25), (n / 2, n / 2), (n * .68, n * .62)], fill=(0, 0, 0, 255), width=n // 11, joint="curve")
    return im.resize((size, size), Image.LANCZOS)


def _tint(ic, color):
    out = Image.new("RGBA", ic.size, color + (0,))
    out.putalpha(ic.getchannel("A"))
    return out


def _weather_icon(kind, size=92):
    n = size * S
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    def sun(cx, cy, r):
        for i in range(12):
            a = 2 * math.pi * i / 12
            d.line([(cx + math.cos(a) * r * 1.25, cy + math.sin(a) * r * 1.25),
                    (cx + math.cos(a) * r * 1.6, cy + math.sin(a) * r * 1.6)], fill=(250, 176, 32), width=n // 26)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 196, 48))
    def cloud(dy, col):
        for x, y, r in ((.30, .52, .17), (.50, .42, .22), (.70, .52, .17)):
            d.ellipse([(x - r) * n, (y - r + dy) * n, (x + r) * n, (y + r + dy) * n], fill=col)
        d.rounded_rectangle([.15 * n, (.50 + dy) * n, .86 * n, (.70 + dy) * n], radius=.1 * n, fill=col)
    if kind == "sun":
        sun(n / 2, n / 2, n * .27)
    elif kind == "part":
        sun(n * .66, n * .34, n * .19)
        cloud(.08, (132, 172, 214))
    elif kind == "cloud":
        cloud(0, (124, 150, 182))
    else:
        cloud(-.12, (96, 122, 156))
        for x in (.3, .5, .7):
            d.line([(x * n, .68 * n), ((x - .05) * n, .86 * n)], fill=(44, 118, 214), width=n // 16)
        if kind == "storm":
            d.polygon([(.54 * n, .58 * n), (.42 * n, .80 * n), (.51 * n, .80 * n), (.46 * n, .98 * n),
                       (.64 * n, .73 * n), (.54 * n, .73 * n)], fill=(255, 190, 40))
    return im.resize((size, size), Image.LANCZOS)


# --- building blocks -----------------------------------------------------------
def _fit(text, maker, max_w, start, smallest):
    d = ImageDraw.Draw(Image.new("L", (4, 4)))
    size = start
    while size > smallest and d.textlength(text, font=maker(size)) > max_w:
        size -= 2
    return maker(size)


def _headline(text, max_w=770, start=104, smallest=54):
    """[(line, is_accent), ...] and size: bold navy lines, the last one in magenta brush."""
    d = ImageDraw.Draw(Image.new("L", (4, 4)))
    words = text.split()
    best = None
    for size in range(start, smallest - 1, -2):
        fb, fa = bold(size), brush_font(int(size * .86))
        lines, line = [], ""
        for w in words:
            t = f"{line} {w}".strip()
            if d.textlength(t, font=fb) <= max_w:
                line = t
            else:
                lines.append(line)
                line = w
        lines = [x for x in lines + [line] if x]
        if len(lines) == 1 and len(words) >= 2:      # always give the accent its own line
            # the first line is the longer one: "Boxing Day / Sales"
            def cost(i):
                a, b = len(" ".join(words[:i])), len(" ".join(words[i:]))
                return (a < b, abs(a - b))
            half = min(range(1, len(words)), key=cost)
            lines = [" ".join(words[:half]), " ".join(words[half:])]
        # never strand a tiny word: move one down from the line above
        while len(lines) > 1 and len(lines[-1]) < 7 and len(lines[-2]) > 14 and len(lines[-2].split()) > 1:
            a = lines[-2].split()
            lines[-2], lines[-1] = " ".join(a[:-1]), f"{a[-1]} {lines[-1]}"
        ok = all(d.textlength(x, font=fb) <= max_w for x in lines[:-1]) and \
            d.textlength(lines[-1], font=fa) <= max_w and len(lines) <= (2 if size > 72 else 3)
        best = (lines[:4], size)
        if ok:
            break
    return best


def _brand(img, kicker, counter, y=30):
    d = ImageDraw.Draw(img)
    f = bold(34)
    t = "MELBOURNE MASALA"
    d.text((W / 2, y), t, font=f, fill=MAGENTA, anchor="ma")
    tw = d.textlength(t, font=f)
    for sx in (-1, 1):
        x = W / 2 + sx * (tw / 2 + 30)
        d.line([(x, y + 18), (x + sx * 70, y + 18)], fill=ORANGE, width=4)
    if kicker:
        kf = body(27, 800)
        k = kicker.upper()
        kw = d.textlength(k, font=kf)
        d.rounded_rectangle([W / 2 - kw / 2 - 26, y + 46, W / 2 + kw / 2 + 26, y + 88], radius=21, fill=ORANGE)
        d.text((W / 2, y + 68), k, font=kf, fill=WHITE, anchor="mm")
    if counter:
        cf = body(28, 800)
        cw = d.textlength(counter, font=cf)
        d.rounded_rectangle([W - 34 - cw - 34, 26, W - 34, 72], radius=23, fill=NAVY)
        d.text((W - 34 - cw / 2 - 17, 50), counter, font=cf, fill=WHITE, anchor="mm")


def _top(img, title, date_text, kicker, counter, seed, start=104):
    """Cream paint panel with brand, headline and the green date stroke. Returns the y below it."""
    lines, size = _headline(title, start=start)
    lh = int(size * 1.02)
    y = 128
    bottom = y + len(lines) * lh + 46
    _stroke(img, (52, 8, W - 52, bottom), CREAM, seed=seed, rough=70)
    img.alpha_composite(_flower(168, (240, 104, 128)), (4, 150))
    img.alpha_composite(_flower(96, (255, 158, 96)), (30, 82))
    img.alpha_composite(_flower(140, (168, 88, 196), True), (W - 150, 168))
    _brand(img, kicker, counter)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        accent = i == len(lines) - 1 and len(lines) > 1
        f = brush_font(int(size * .86)) if accent else bold(size)
        d.text((W / 2, y + i * lh + size * .5), line, font=f, fill=MAGENTA if accent else NAVY, anchor="mm")
    if date_text:
        f = _fit(date_text, lambda s: body(s, 800), 640, 46, 28)
        tw = d.textlength(date_text, font=f)
        x0, x1 = W / 2 - tw / 2 - 124, W / 2 + tw / 2 + 96
        _stroke(img, (x0, bottom - 34, x1, bottom + 48), GREEN, seed=seed + 1, rough=44)
        d = ImageDraw.Draw(img)
        img.alpha_composite(_tint(F.icon("calendar", 44), WHITE), (int(W / 2 - tw / 2 - 48), bottom - 16))
        d.text((W / 2 + 14, bottom + 9), date_text, font=f, fill=WHITE, anchor="mm")
        bottom += 48
    return bottom


def _chips(img, items, y, cols=3, h=92):
    """Rows of colourful chips: (icon, text)."""
    gap, x0 = 16, 44
    d = ImageDraw.Draw(img)
    for r in range(0, len(items), cols):
        row = items[r:r + cols]
        cw = (W - 2 * x0 - gap * (len(row) - 1)) / len(row)
        for i, (kind, text) in enumerate(row):
            line, fill = CHIPS[(r + i) % len(CHIPS)]
            x = x0 + i * (cw + gap)
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle([x, y + 5, x + cw, y + h + 5], radius=h / 2.4, fill=(20, 20, 40, 90))
            img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(7)))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle([x, y, x + cw, y + h], radius=h / 2.4, fill=fill, outline=line, width=3)
            room = cw - 100
            for size in range(34, 21, -1):
                f = body(size, 700)
                lines = F._wrap(d, text, f, room)
                if len(lines) <= 2 and all(d.textlength(t, font=f) <= room for t in lines):
                    break
            lines = lines[:2]
            tw = max(d.textlength(t, font=f) for t in lines)
            sx = x + (cw - tw - 58) / 2
            img.alpha_composite(_tint(_icon(kind, 44), line), (int(sx), int(y + h / 2 - 22)))
            lh = f.size * .98
            for j, t in enumerate(lines):
                d.text((sx + 58, y + h / 2 + (j - (len(lines) - 1) / 2) * lh + 2), t, font=f, fill=NAVY, anchor="lm")
        y += h + 14
    return y


def _bottom(img, text, seed):
    """Rangoli corners, the magenta 'Swipe' stroke and the follow line."""
    r = _rangoli(300)
    for x in (-150, W - 150):
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        layer.paste(r, (x, H - 150))
        img.alpha_composite(layer)
    d = ImageDraw.Draw(img)
    f = brush_font(46)
    tw = d.textlength(text, font=f)
    arrow = text != "Save this post" and text != "See our post"
    extra = 74 if arrow else 0
    _stroke(img, (W / 2 - tw / 2 - extra / 2 - 80, H - 146, W / 2 + tw / 2 + extra / 2 + 80, H - 62), MAGENTA, seed=seed, rough=48)
    d = ImageDraw.Draw(img)
    cy = H - 104
    d.text((W / 2 - extra / 2, cy), text, font=f, fill=WHITE, anchor="mm")
    if arrow:
        ax = W / 2 + tw / 2 - extra / 2 + 26
        d.line([(ax, cy), (ax + 52, cy)], fill=WHITE, width=7)
        d.line([(ax + 32, cy - 18), (ax + 52, cy), (ax + 32, cy + 18)], fill=WHITE, width=7, joint="curve")
    ff = body(29, 700)
    fw = d.textlength(F.FOLLOW, font=ff)
    d.rounded_rectangle([W / 2 - fw / 2 - 22, H - 56, W / 2 + fw / 2 + 22, H - 16], radius=20, fill=CREAM)
    d.text((W / 2, H - 35), F.FOLLOW, font=ff, fill=NAVY, anchor="mm")


def _offer(img, text, y):
    """Big tilted sticker with the offer, on the right above the chips."""
    if not text:
        return
    f = _fit(text, bold, 560, 74, 44)
    d = ImageDraw.Draw(img)
    tw = int(d.textlength(text, font=f))
    st = Image.new("RGBA", (tw + 90, f.size + 58), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st)
    sd.rounded_rectangle([3, 3, st.width - 4, st.height - 4], radius=30, fill=(255, 206, 54, 255), outline=WHITE + (255,), width=6)
    sd.text((st.width / 2, st.height / 2), text, font=f, fill=MAGENTA, anchor="mm")
    st = st.rotate(3, expand=True, resample=Image.BICUBIC)
    x, yy = W - st.width - 40, int(y - st.height - 8)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh.paste((0, 0, 0, 110), (x, yy + 8), st.getchannel("A"))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9)))
    img.alpha_composite(st, (x, yy))


def _seed(text):
    return sum(ord(c) * (i + 1) for i, c in enumerate(text)) % 9973


def _save(img, out_path):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


# --- weekend forecast ----------------------------------------------------------
CODES = [((0, 1), "sun", "Sunny"), ((2,), "part", "Partly cloudy"), ((3,), "cloud", "Cloudy"),
         ((45, 48), "cloud", "Foggy"), ((51, 53, 55, 56, 57), "rain", "Light drizzle"),
         ((61, 63, 65, 66, 67), "rain", "Rain"), ((80, 81, 82), "rain", "Showers"),
         ((95, 96, 99), "storm", "Storms")]


@lru_cache(maxsize=1)
def _daily():
    import requests
    r = requests.get("https://api.open-meteo.com/v1/forecast?latitude=-37.8136&longitude=144.9631"
                     "&daily=weather_code,temperature_2m_max&timezone=Australia%2FMelbourne&forecast_days=7",
                     timeout=30)
    r.raise_for_status()
    d = r.json()["daily"]
    return {t: (c, m) for t, c, m in zip(d["time"], d["weather_code"], d["temperature_2m_max"])}


def weekend_forecast(sat):
    """[(day label, icon, '24°C', 'Showers')] for Saturday and Sunday; [] if not available."""
    try:
        out = []
        for day in (sat, sat + timedelta(days=1)):
            code, top = _daily()[day.isoformat()]
            kind, word = next(((k, w) for cs, k, w in CODES if int(code) in cs), ("cloud", "Cloudy"))
            out.append((day.strftime("%a %-d %b").upper(), kind, f"{round(top)}°C", word))
        return out
    except Exception as exc:
        print(f"  weekend forecast not available: {exc}", file=sys.stderr)
        return []


def _weather_cards(img, days, y):
    cw, h, gap = 440, 136, 24
    x = (W - 2 * cw - gap) / 2
    for label, kind, top, word in days:
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([x, y + 20, x + cw, y + 20 + h], radius=28, fill=(236, 246, 255), outline=BLUE, width=3)
        lf = body(30, 800)
        lw = d.textlength(label, font=lf)
        d.rounded_rectangle([x + cw / 2 - lw / 2 - 28, y, x + cw / 2 + lw / 2 + 28, y + 42], radius=21, fill=BLUE)
        d.text((x + cw / 2, y + 22), label, font=lf, fill=WHITE, anchor="mm")
        img.alpha_composite(_weather_icon(kind), (int(x + 40), int(y + 50)))
        d = ImageDraw.Draw(img)
        d.line([(x + 160, y + 60), (x + 160, y + 138)], fill=BLUE, width=2)
        cx = x + 160 + (cw - 160) / 2
        d.text((cx, y + 84), top, font=bold(58), fill=NAVY, anchor="mm")
        d.text((cx, y + 130), word, font=body(28, 600), fill=NAVY, anchor="mm")
        x += cw + gap
    return y + 20 + h


# --- slides --------------------------------------------------------------------
def _cue(counter):
    n, _, total = counter.partition("/")
    if not counter:
        return "Save this post"
    if n == total:
        return "See our post" if F.CUE == "Tap" else "Save this post"
    return f"{F.CUE} for more"


def render_event(e: Event, out_path: Path, photo, credit=None, why=None, counter="") -> Path:
    img = F._base(photo)
    seed = _seed(e.id or e.title)
    when = F._when(e)
    _top(img, e.title or "Melbourne Masala", when.split(" · ")[0], F.CATEGORY_KICKER.get(e.category, "What's on"),
         counter, seed)
    area, venue = F._area(e), F._short_venue(e)
    place = venue if not area or area == venue or e.category != "deal" else area
    items = [("pin", place)]
    if e.time and len(e.time) <= 26:
        items.append(("clock", e.time))
    price = F._short_price(e)
    if e.category == "info":
        items.append(("star", "Stay safe: see caption" if e.id.startswith("alert-")
                      else "Plan ahead: see caption"))
    elif price and len(price) <= 34 and e.category != "deal":
        items.append(("ticket", price))
    else:
        items.append((F.CATEGORY_ICON.get(e.category, "star"), "Details in caption"))
    y = H - 260
    if e.category == "deal":
        _offer(img, F._offer(e.price), y)
    _chips(img, items, y)
    _bottom(img, _cue(counter), seed + 7)
    F._credit(img, credit)
    return _save(img, out_path)


def render_cover(date_text: str, out_path: Path, photo, events, credit=None, counter="") -> Path:
    img = F._base(photo)
    y = _top(img, "This Weekend in Melbourne", date_text, "Weekend guide", counter, 11, start=112)
    first = min((e.event_date for e in events if e.event_date), default=None)
    if first:
        from .weekend import weekend_window
        days = weekend_forecast(weekend_window()[0] + timedelta(days=1))
        if days:
            y = _weather_cards(img, days, y + 18)
    items = []
    for e in events:
        c = F.COVER_COLS.get(e.category)
        if c and c not in items:
            items.append(c)
    items = items[:5] + [("calendar", f"{len(events)} picks inside")]
    rows = (len(items) + 2) // 3
    _chips(img, items, H - 168 - rows * 106)
    _bottom(img, f"{F.CUE} to explore", 23)
    F._credit(img, credit)
    return _save(img, out_path)


def render_group_cover(title: str, kicker: str, date_text: str, out_path: Path, photo, items,
                       kind="event", credit=None, counter="") -> Path:
    import re
    img = F._base(photo)
    _top(img, title, date_text, kicker, counter, _seed(title), start=116)
    places = {F._area(e) or F._short_venue(e) for e in items}
    word = {"deal": "sales", "movie": "movies"}.get(kind, "picks")
    ic = {"deal": "tag", "movie": "ticket"}.get(kind, "star")
    y = H - 260
    if kind == "deal":
        pct = [int(x) for e in items for x in re.findall(r"(\d+)% off", e.price or "", re.I)]
        _offer(img, f"Up to {max(pct)}% off" if pct else "", y)
    _chips(img, [(ic, f"{len(items)} {word} inside"),
                 ("pin", f"{len(places)} suburbs" if len(places) > 1 else (next(iter(places)) or "Melbourne")),
                 ("star", "Details on each slide")], y)
    _bottom(img, f"{F.CUE} to explore", _seed(title) + 3)
    F._credit(img, credit)
    return _save(img, out_path)


def render_list(out_path: Path, photo, events, counter="") -> Path:
    img = F._base(photo).filter(ImageFilter.GaussianBlur(5))
    y = _top(img, "This Weekend's Picks", "", "Weekend guide", counter, 31, start=92) + 22
    n = max(1, len(events))
    row = min(112, int((H - 166 - y) / n) - 12)
    for i, e in enumerate(events):
        line, fill = CHIPS[i % len(CHIPS)]
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([52, y, W - 52, y + row], radius=row / 2.6, fill=fill, outline=line, width=3)
        isz = min(50, row - 28)
        img.alpha_composite(_tint(F.icon(F.CATEGORY_ICON.get(e.category, "star"), isz), line), (86, int(y + (row - isz) / 2)))
        tf, sf = body(34 if row >= 90 else 28, 800), body(27 if row >= 90 else 22, 600)
        t = e.title
        while d.textlength(t, font=tf) > W - 270 and len(t) > 8:
            t = t.rstrip("…")[:-1].rstrip() + "…"
        sub = " · ".join(x for x in [F._when(e).split(" · ")[0], F._short_venue(e)] if x)
        d.text((162, y + row * .34), t, font=tf, fill=NAVY, anchor="lm")
        d.text((162, y + row * .72), sub, font=sf, fill=line, anchor="lm")
        y += row + 12
    _bottom(img, _cue(counter), 37)
    return _save(img, out_path)
