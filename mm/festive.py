"""The 'festive' Melbourne Masala look: a warm, colourful real Melbourne photo, a soft
cream haze at the top with an elegant maroon serif headline, a maroon date ribbon,
and a cream info panel with small icons. Used for single posts and the weekend
carousel (cover, picks list, one slide per event)."""
import math
from pathlib import Path

import re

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
    "movie": "Desi cinema", "info": "Community notice",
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
    """Golden-hour look from a real photo: brighter, warmer, more colourful, with a
    soft glow on the highlights."""
    p = photo.convert("RGB")
    p = ImageEnhance.Color(p).enhance(1.32)
    p = ImageEnhance.Contrast(p).enhance(1.04)
    a = np.asarray(p).astype(np.float32)
    lum = a.mean(axis=2, keepdims=True) / 255.0
    a = a + (1 - lum) * 18                      # lift the shadows a little
    a[..., 0] += 14 * lum[..., 0] + 4           # warm highlights
    a[..., 1] += 5 * lum[..., 0]
    a[..., 2] -= 10 * lum[..., 0]
    base = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    # bloom: blurred bright areas, screened back on (done small, then scaled up)
    small = base.resize((base.width // 4, base.height // 4))
    bright = small.point(lambda v: max(0, v - 150) * 2.4).filter(ImageFilter.GaussianBlur(10))
    bright = bright.resize(base.size, Image.BILINEAR)
    b = np.asarray(base).astype(np.float32)
    g = np.asarray(bright).astype(np.float32) * 0.45
    out = 255 - (255 - b) * (255 - g) / 255
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def colourfulness(img: Image.Image) -> float:
    """Hasler & Süsstrunk colourfulness, used to prefer vivid photos."""
    a = np.asarray(img.convert("RGB").resize((160, 200))).astype(np.float32)
    rg = a[..., 0] - a[..., 1]
    yb = 0.5 * (a[..., 0] + a[..., 1]) - a[..., 2]
    return float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))


def _haze(img, solid_to, clear_at, strength=0.8):
    """Soft pastel sunset sky at the top (lavender, rose, peach), fading into the photo,
    so the headline sits on a glowing sky."""
    ys = np.arange(H, dtype=np.float32)
    a = np.clip((clear_at - ys) / max(1, clear_at - solid_to), 0, 1)
    a = a * a * (3 - 2 * a)
    a = np.where(ys < solid_to, 1.0, a) * strength
    stops = [(0.0, (238, 220, 240)), (0.45, (252, 226, 232)), (0.8, (255, 238, 224)),
             (1.0, (255, 246, 234))]
    t = np.clip(ys / max(1, clear_at), 0, 1)
    col = np.zeros((H, 3), np.float32)
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        m = (t >= t0) & (t <= t1)
        k = ((t[m] - t0) / (t1 - t0))[:, None]
        col[m] = np.array(c0) * (1 - k) + np.array(c1) * k
    rgb = np.repeat(col[:, None, :], W, axis=1).astype(np.uint8)
    alpha = (np.repeat(a[:, None], W, axis=1) * 255).astype(np.uint8)
    layer = Image.fromarray(np.dstack([rgb, alpha]), "RGBA")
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
                 "cricket": "ball", "afl": "ball", "deal": "tag", "welcome": "star", "other": "star",
                 "movie": "ticket", "info": "calendar"}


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


def _skyline(d, cx, base, color, w=3):
    """Little line drawing of Melbourne's skyline: Arts Centre spire, Eureka Tower and towers."""
    pts = [(-150, 0), (-150, -22), (-128, -22), (-128, -38), (-104, -38), (-104, -16), (-90, -16),
           (-90, -50), (-66, -50), (-66, -28), (-50, -28), (-36, -30), (-28, -86), (-20, -30),
           (-8, -30), (-8, -60), (6, -60), (6, -104), (14, -112), (22, -104), (22, -60),
           (40, -60), (40, -40), (58, -40), (58, -70), (80, -70), (80, -34), (98, -34), (98, -48),
           (120, -48), (120, -20), (150, -20), (150, 0)]
    k = 0.5
    d.line([(cx + x * k * 1.3, base + y * k) for x, y in pts], fill=color, width=w, joint="curve")


def _brand(img, counter=""):
    d = ImageDraw.Draw(img)
    _skyline(d, W / 2, 74, MAROON)
    f = serif(54, 600, italic=False)
    text = "Melbourne Masala"
    _glow_text(img, (W / 2, 76), text, f, MAROON, anchor="ma")
    d = ImageDraw.Draw(img)
    tw = d.textlength(text, font=f)
    y = 112
    for x0, x1 in ((W / 2 - tw / 2 - 150, W / 2 - tw / 2 - 22), (W / 2 + tw / 2 + 22, W / 2 + tw / 2 + 150)):
        d.line([(x0, y), (x1, y)], fill=GOLD, width=3)
    # maroon swoosh under the name
    sw = Image.new("RGBA", (W * 2, 120), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sw)
    sd.ellipse([W - 300, -150, W + 300, 70], outline=MAROON + (255,), width=7)
    sd.rectangle([0, 0, W * 2, 30], fill=(0, 0, 0, 0))
    sw = sw.resize((W, 60), Image.LANCZOS)
    img.alpha_composite(sw, (0, 128))
    if counter:
        cf = serif(36, 600, italic=False)
        cw = d.textlength(counter, font=cf)
        d.rounded_rectangle([W - M - cw - 34, 36, W - M + 14, 96], radius=30, fill=MAROON)
        d.text((W - M - cw / 2 - 10, 66), counter, font=cf, fill=CREAM, anchor="mm")


def _leaf(d, x, y, flip=1):
    """Small gold sprig of three leaves."""
    for i, (dx, dy, r) in enumerate(((0, 0, 11), (-12 * flip, -9, 8), (-12 * flip, 9, 8))):
        cx, cy = x + dx, y + dy
        d.ellipse([cx - r, cy - r / 2.2, cx + r, cy + r / 2.2], fill=GOLD)
    d.line([(x - 22 * flip, y), (x + 10 * flip, y)], fill=GOLD, width=3)


def _pill(img, cy, text, font=None):
    """Cream pill with a gold border and little gold sprigs, holding a short italic label."""
    font = font or serif(44, 600)
    d = ImageDraw.Draw(img)
    tw = d.textlength(text, font=font)
    w = tw + 150
    x0 = (W - w) / 2
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle([x0 + 4, cy - 34, x0 + w + 4, cy + 44], radius=40,
                                            fill=(120, 60, 40, 60))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(6)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x0, cy - 38, x0 + w, cy + 38], radius=38, fill=PANEL, outline=GOLD, width=4)
    d.rounded_rectangle([x0 + 7, cy - 31, x0 + w - 7, cy + 31], radius=31, outline=GOLD, width=1)
    _leaf(d, x0 + 44, cy, 1)
    _leaf(d, x0 + w - 44, cy, -1)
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


def _headline_height(text, max_lines=3, start=104, smallest=58, max_h=360):
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    for size in range(start, smallest - 1, -4):
        f = serif(size, 800)
        lines = _wrap(d, text, f, W - 2 * M - 20)
        if len(lines) <= max_lines and len(lines) * size * 1.06 <= max_h:
            break
    return len(lines[:max_lines]) * int(f.size * 1.06)


def _headline(img, y, text, max_lines=3, start=104, smallest=58, max_h=360):
    d = ImageDraw.Draw(img)
    for size in range(start, smallest - 1, -4):
        f = serif(size, 800)
        lines = _wrap(d, text, f, W - 2 * M - 20)
        if len(lines) <= max_lines and len(lines) * size * 1.06 <= max_h:
            break
    lh = int(f.size * 1.06)
    shadow = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shadow)
    for i, line in enumerate(lines[:max_lines]):
        sd.text((W / 2 + 3, y + i * lh + 5), line, font=f, fill=110, anchor="ma")
    layer = Image.new("RGBA", (W, H), (90, 20, 30, 0))
    layer.putalpha(shadow.filter(ImageFilter.GaussianBlur(5)))
    img.alpha_composite(layer)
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


def _subtitle(img, y, text, max_lines=2):
    """Italic line under the ribbon, with a small gold flourish beneath."""
    d = ImageDraw.Draw(img)
    for size in (42, 38, 34):
        f = serif(size, 500)
        lines = _wrap(d, text, f, W - 2 * M - 80)
        if len(lines) <= max_lines:
            break
    lines = lines[:max_lines]
    lh = int(f.size * 1.25)
    for i, line in enumerate(lines):
        _glow_text(img, (W / 2, y + i * lh), line, f, INK, anchor="ma", radius=9)
    yy = y + len(lines) * lh + 18
    fl = Image.new("RGBA", (W * 2, 60), (0, 0, 0, 0))
    ImageDraw.Draw(fl).arc([W - 260, -40, W + 260, 50], 20, 160, fill=GOLD + (255,), width=6)
    img.alpha_composite(fl.resize((W, 30), Image.LANCZOS), (0, int(yy)))
    return yy + 30


def _strip(img, cols, footer, bottom=H - 40):
    """Cream strip of icon columns along the bottom, with pointed gold-edged ends,
    and the follow line underneath. cols: [(icon kind, text), ...]"""
    n = max(1, len(cols))
    lab_f = serif(36 if n <= 3 else 31 if n == 4 else 28, 600, italic=False)
    foot_f = serif(31, 600)
    h = 262
    top = bottom - h
    x0, x1 = M - 20, W - M + 20
    tip = 34
    shape = [(x0 + tip, top), (x1 - tip, top), (x1, top + h / 2), (x1 - tip, bottom),
             (x0 + tip, bottom), (x0, top + h / 2)]
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon([(x + 4, y + 8) for x, y in shape], fill=(90, 40, 20, 90))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.polygon(shape, fill=PANEL + (246,))
    ld.line(shape + [shape[0]], fill=GOLD + (255,), width=4, joint="curve")
    inner = [(x0 + tip + 2, top + 9), (x1 - tip - 2, top + 9), (x1 - 12, top + h / 2),
             (x1 - tip - 2, bottom - 9), (x0 + tip + 2, bottom - 9), (x0 + 12, top + h / 2)]
    ld.line(inner + [inner[0]], fill=GOLD + (200,), width=1)
    img.alpha_composite(layer)
    d = ImageDraw.Draw(img)
    cw = (x1 - x0 - 2 * tip) / n
    body_bottom = bottom - 64
    for i, (kind, text) in enumerate(cols):
        cx = x0 + tip + cw * (i + 0.5)
        img.alpha_composite(icon(kind, 58), (int(cx - 29), int(top + 26)))
        lines = _wrap(d, text, lab_f, cw - 24)[:2]
        lh = int(lab_f.size * 1.18)
        ty = top + 100 + (2 - len(lines)) * lh / 2
        for line in lines:
            d.text((cx, ty), line, font=lab_f, fill=INK, anchor="ma")
            ty += lh
        if i < n - 1:
            d.line([(x0 + tip + cw * (i + 1), top + 34), (x0 + tip + cw * (i + 1), body_bottom - 6)],
                   fill=GOLD, width=2)
    d.line([(W / 2 - 230, body_bottom + 4), (W / 2 + 230, body_bottom + 4)], fill=GOLD + (160,), width=1)
    d.text((W / 2, bottom - 32), footer, font=foot_f, fill=MAROON, anchor="mm")
    return top


def _short_venue(e: Event) -> str:
    v = (e.venue or "").strip()
    if not v:
        return "Melbourne"
    parts = [p.strip() for p in v.split(",") if p.strip()]
    name = parts[0]
    # a street address first? use the suburb instead
    if name[:1].isdigit() and len(parts) > 1:
        name = parts[-1]
    return _place(name)[:44] or "Melbourne"


def _short_price(e: Event) -> str:
    p = (e.price or "").strip()
    if not p:
        return ""
    p = p.split("·")[0].split("(")[0].strip().rstrip(",;")
    return p if p.lower() != "free" else "Free entry"


def _time_short(e: Event) -> str:
    when = _when(e)
    return when.replace(" · ", "\n", 1) if when else "Date TBC"


def _credit(img, credit):
    if credit and credit.get("name") and config.SHOW_PHOTO_CREDIT:
        d = ImageDraw.Draw(img)
        t = f"Photo: {credit['name']} / {credit.get('site', 'Pixabay')}"
        f = sans(19, "Regular")
        d.text((W - M - 6, H - 24), t, font=f, fill=(255, 255, 255), anchor="rm",
               stroke_width=2, stroke_fill=(60, 30, 30))


def _base(photo):
    # AI pictures already have the golden-hour look; real photos get it added.
    graded = photo.convert("RGB") if photo.info.get("ai") else warm(photo)
    return _cover(graded, W, H).convert("RGBA")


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
    title = e.title or "Melbourne Masala"
    when = _when(e)
    line = next((w_ for w_ in (why or []) if w_), "")
    # Work out where the text ends, so the pastel sky covers all of it.
    y_end = 290 + _headline_height(title, max_h=330) + (140 if when else 0) + (130 if line else 0)
    _haze(img, solid_to=y_end - 80, clear_at=y_end + 170, strength=0.9)
    _brand(img, counter)
    _pill(img, 226, CATEGORY_KICKER.get(e.category, "What's on"))
    y = _headline(img, 290, title, max_h=330)
    if when:
        _ribbon(img, y + 70, when)
        y += 140
    if line:
        _subtitle(img, y + 14, line)
    price = _short_price(e)
    cols = [("pin", _short_venue(e)),
            ("ticket", price) if price else ("calendar", when.split(" · ")[0] or "Date in caption"),
            (CATEGORY_ICON.get(e.category, "star"), "Details in caption")]
    _strip(img, cols, FOLLOW)
    _credit(img, credit)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


SPICE = {"indian_music": "desi music", "comedy": "comedy", "temple": "temple events",
         "festival": "festivals", "cricket": "cricket", "afl": "footy", "other": "city fun",
         "deal": "deals"}


COVER_COLS = {"indian_music": ("music", "Desi Music"), "comedy": ("mic", "Comedy Nights"),
              "temple": ("diya", "Temple & Culture"), "festival": ("sparkle", "Festivals"),
              "cricket": ("ball", "Cricket"), "afl": ("ball", "Footy"),
              "other": ("star", "City Fun"), "movie": ("ticket", "Desi Cinema")}


def render_cover(date_text: str, out_path: Path, photo, events, credit=None, counter="") -> Path:
    img = _base(photo)
    _haze(img, solid_to=640, clear_at=900, strength=0.9)
    _brand(img, counter)
    _pill(img, 226, "Weekend Guide")
    y = _headline(img, 290, "This Weekend in Melbourne", max_lines=2, start=116)
    _ribbon(img, y + 70, date_text)
    kinds = []
    for e in events:
        k = SPICE.get(e.category)
        if k and k not in kinds:
            kinds.append(k)
    sub = (", ".join(kinds[:3]) + " & more") if kinds else "Things to do all weekend"
    sub = sub[0].upper() + sub[1:] + "."
    _subtitle(img, y + 154, sub, max_lines=1)
    cols = []
    for e in events:
        c = COVER_COLS.get(e.category)
        if c and c not in cols:
            cols.append(c)
    cols = cols[:4] + [("calendar", f"{len(events)} Picks Inside")]
    _strip(img, cols, FOLLOW)
    _credit(img, credit)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


def render_list(out_path: Path, photo, events, counter="") -> Path:
    """'This Weekend's Picks': one cream row per event with its icon."""
    img = _base(photo).filter(ImageFilter.GaussianBlur(6))
    _haze(img, solid_to=H, clear_at=H + 1, strength=0.55)
    _brand(img, counter)
    _pill(img, 226, "Weekend Guide")
    y = _headline(img, 290, "This Weekend's Picks", max_lines=1, start=96, max_h=120) + 26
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


# =====================================================================================
# Light design ("option A", Dec 2026): the picture stays clear. A light cream fade only
# behind the header at the top, a Yatra One headline, a maroon date pill, and a slim
# info bar at the bottom with the follow line.
# =====================================================================================
CUE = "Swipe"   # "Tap" while drawing Story versions of the slides


def yatra(size):
    return ImageFont.truetype(str(FONTS / "YatraOne-Regular.ttf"), size)


def marcellus(size):
    return ImageFont.truetype(str(FONTS / "Marcellus-Regular.ttf"), size)


def follow_font(size):
    f = ImageFont.truetype(str(FONTS / "CormorantGaramond-Italic.ttf"), size)
    try:
        f.set_variation_by_axes([600])
    except Exception:
        pass
    return f


def _fade_top(img, clear_at, strength=0.93):
    """Cream fade behind the header only, clear below `clear_at`."""
    clear_at = int(min(H, clear_at))
    ys = np.linspace(0, 1, clear_at)[:, None]
    a = strength * (1 - ys * ys * (3 - 2 * ys)) * 255
    layer = np.zeros((clear_at, W, 4), np.uint8)
    layer[..., :3] = CREAM if len(CREAM) == 3 else CREAM[:3]
    layer[..., 3] = np.repeat(a, W, 1).astype(np.uint8)
    img.alpha_composite(Image.fromarray(layer, "RGBA"))


def _soft_text(img, xy, text, font, fill, anchor="ma", halo=(255, 250, 240), blur=8):
    """Text with a soft cream halo so it reads over any picture."""
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).text((xy[0] + 1, xy[1] + 2), text, font=font, fill=255, anchor=anchor)
    halo_l = Image.new("RGBA", (W, H), halo + (0,))
    halo_l.putalpha(m.filter(ImageFilter.GaussianBlur(blur)))
    img.alpha_composite(halo_l)
    ImageDraw.Draw(img).text(xy, text, font=font, fill=fill, anchor=anchor)


def _header(img, kicker, counter=""):
    """Skyline mark, MELBOURNE MASALA, gold rules, and the kicker pill (e.g. WHAT'S ON)."""
    d = ImageDraw.Draw(img)
    _skyline(d, W / 2, 62, MAROON, 2)
    d.text((W / 2, 66), "MELBOURNE MASALA", font=marcellus(30), fill=MAROON, anchor="ma")
    for x0, x1 in ((W / 2 - 250, W / 2 - 170), (W / 2 + 170, W / 2 + 250)):
        d.line([(x0, 84), (x1, 84)], fill=GOLD, width=2)
    k = kicker.upper()
    kf = sans(22, "SemiBold")
    kw = d.textlength(k, font=kf)
    d.rounded_rectangle([W / 2 - kw / 2 - 30, 112, W / 2 + kw / 2 + 30, 150], radius=19,
                        fill=PANEL, outline=GOLD, width=2)
    d.text((W / 2, 131), k, font=kf, fill=MAROON, anchor="mm")
    for sx in (-1, 1):
        x = W / 2 + sx * (kw / 2 + 54)
        d.polygon([(x, 124), (x + 7, 131), (x, 138), (x - 7, 131)], fill=GOLD)
    if counter:
        cf = sans(24, "SemiBold")
        cw = d.textlength(counter, font=cf)
        d.rounded_rectangle([W - 44 - cw - 32, 36, W - 44, 76], radius=20, fill=MAROON)
        d.text((W - 44 - cw / 2 - 16, 56), counter, font=cf, fill=CREAM, anchor="mm")


def _title_lines(text, max_lines=3, start=66, smallest=46):
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    for size in range(start, smallest - 1, -2):
        f = yatra(size)
        lines = _wrap(d, text, f, W - 150)
        if len(lines) <= max_lines:
            return f, lines
    return f, lines[:max_lines]


def _title(img, y, f, lines):
    lh = int(f.size * 1.12)
    for i, line in enumerate(lines):
        _soft_text(img, (W / 2, y + i * lh), line, f, MAROON)
    return y + len(lines) * lh


def _date_pill(img, y, text):
    d = ImageDraw.Draw(img)
    tf = sans(26, "SemiBold")
    while d.textlength(text, font=tf) > W - 220 and tf.size > 18:
        tf = sans(tf.size - 1, "SemiBold")
    tw = d.textlength(text, font=tf)
    d.rounded_rectangle([W / 2 - tw / 2 - 26, y, W / 2 + tw / 2 + 26, y + 48], radius=24, fill=MAROON)
    d.text((W / 2, y + 24), text, font=tf, fill=CREAM, anchor="mm")
    return y + 48


def _info_bar(img, items, footer=FOLLOW):
    """Slim cream bar at the bottom: up to 3 (icon, text) items, then the follow line."""
    top = H - 150
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([40, top, W - 40, H - 36], radius=26, fill=(0, 0, 0, 90))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([40, top, W - 40, H - 36], radius=26, fill=PANEL + (242,), outline=GOLD, width=2)
    n = max(1, len(items))
    cw = (W - 80) / n
    for i, (kind, text) in enumerate(items):
        tf = sans(25, "SemiBold")
        while d.textlength(text, font=tf) > cw - 70 and tf.size > 18:
            tf = sans(tf.size - 1, "SemiBold")
        while d.textlength(text, font=tf) > cw - 70 and len(text) > 6:
            text = text[:-2].rstrip() + "…"
        tw = d.textlength(text, font=tf)
        cx = 40 + cw * (i + 0.5)
        x0 = cx - (tw + 40) / 2
        img.alpha_composite(icon(kind, 30), (int(x0), top + 22))
        d.text((x0 + 40, top + 37), text, font=tf, fill=INK, anchor="lm")
        if i < n - 1:
            d.line([(40 + cw * (i + 1), top + 18), (40 + cw * (i + 1), top + 56)], fill=GOLD, width=1)
    d.line([(W / 2 - 200, top + 72), (W / 2 + 200, top + 72)], fill=GOLD, width=1)
    d.text((W / 2, top + 94), footer, font=follow_font(28), fill=MAROON, anchor="mm")


def _place(text: str) -> str:
    """'Dandenong South VIC 3175 (next door to ...)' -> 'Dandenong South'."""
    t = re.sub(r"\([^)]*\)?", "", text or "")
    t = re.sub(r"\b(VIC|Victoria|Australia)\b\.?", "", t, flags=re.I)
    t = re.sub(r"\b\d{4}\b", "", t)
    return " ".join(t.replace(" ,", ",").split()).strip(" ,-–&")


def _area(e: Event) -> str:
    parts = [_place(p) for p in (e.venue or "").split(",") if _place(p)]
    return parts[-1] if len(parts) > 1 else ""


def _offer(price: str) -> str:
    """Short badge text taken word for word from the offer: 'Up to 80% off'. '' if none fits."""
    p = (price or "").strip()
    m = re.search(r"(?:up to |extra |further )?\d+% off", p, re.I)
    text = m.group(0) if m else re.split(r"[;·(,]", p)[0].strip()
    return text[:1].upper() + text[1:] if 0 < len(text) <= 26 else ""


def _offer_badge(img, text):
    """Large maroon and gold offer label sitting just above the info bar."""
    if not text:
        return
    size = 54
    d = ImageDraw.Draw(img)
    while d.textlength(text, font=sans(size, "SemiBold")) > W - 260 and size > 34:
        size -= 2
    f = sans(size, "SemiBold")
    tw, h, bottom = d.textlength(text, font=f), size + 44, H - 178
    box = [W / 2 - tw / 2 - 44, bottom - h, W / 2 + tw / 2 + 44, bottom]
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([box[0], box[1] + 8, box[2], box[3] + 8], radius=h / 2, fill=(0, 0, 0, 120))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, radius=h / 2, fill=MAROON, outline=GOLD, width=4)
    d.text((W / 2, bottom - h / 2), text, font=f, fill=CREAM, anchor="mm")


def render_event(e: Event, out_path: Path, photo, credit=None, why=None, counter="") -> Path:
    img = _base(photo)
    f, lines = _title_lines(e.title or "Melbourne Masala")
    when = _when(e)
    y_end = 168 + len(lines) * int(f.size * 1.12) + (64 if when else 0)
    _fade_top(img, y_end + 150)
    _header(img, CATEGORY_KICKER.get(e.category, "What's on"), counter)
    y = _title(img, 168, f, lines)
    if when:
        area = _area(e)
        _date_pill(img, y + 16, when + (f"  ·  {area}" if area and len(when) < 26 else ""))
    price = _short_price(e)
    items = [("pin", _short_venue(e)), ("calendar", when.split(" · ")[0] if when else "Date in caption"),
             ("star", "Stay safe: see caption") if e.category == "info" else ("ticket", price or "See caption")]
    if e.category == "deal":
        n, _, total = counter.partition("/")
        cue = "See caption" if not counter else ("See our post" if CUE == "Tap" else "Save this post") if n == total else f"{CUE} for more"
        items = [("pin", _area(e) or _short_venue(e)), items[1], ("star", cue)]
        _offer_badge(img, _offer(e.price))
    _info_bar(img, items)
    _credit(img, credit)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


def render_cover(date_text: str, out_path: Path, photo, events, credit=None, counter="") -> Path:
    img = _base(photo)
    f, lines = _title_lines("This Weekend in Melbourne", max_lines=2, start=72)
    y_end = 168 + len(lines) * int(f.size * 1.12) + 64
    _fade_top(img, y_end + 150)
    _header(img, "Weekend Guide", counter)
    y = _title(img, 168, f, lines)
    _date_pill(img, y + 16, date_text)
    items = []
    for e in events:
        c = COVER_COLS.get(e.category)
        if c and c not in items:
            items.append(c)
    items = items[:2] + [("calendar", f"{len(events)} picks inside")]
    _info_bar(img, items)
    _credit(img, credit)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


def render_list(out_path: Path, photo, events, counter="") -> Path:
    """'This Weekend's Picks': one cream row per event, over the softened picture."""
    img = _base(photo).filter(ImageFilter.GaussianBlur(6))
    _haze(img, solid_to=H, clear_at=H + 1, strength=0.5)
    _header(img, "Weekend Guide", counter)
    f, lines = _title_lines("This Weekend's Picks", max_lines=1, start=66)
    y = _title(img, 168, f, lines) + 24
    d = ImageDraw.Draw(img)
    n = len(events)
    avail = H - 170 - y
    row_h = min(112, int(avail / max(1, n)) - 12)
    tf, sf = sans(30 if row_h >= 100 else 26), sans(23 if row_h >= 100 else 21, "Regular")
    for e in events:
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle([M + 10, y, W - M - 10, y + row_h], radius=row_h // 2.6,
                                                fill=PANEL + (244,), outline=GOLD + (255,), width=2)
        img.alpha_composite(layer)
        d = ImageDraw.Draw(img)
        isz = min(44, row_h - 40)
        img.alpha_composite(icon(CATEGORY_ICON.get(e.category, "star"), isz), (M + 42, int(y + (row_h - isz) / 2)))
        d.line([(M + 106, y + 18), (M + 106, y + row_h - 18)], fill=GOLD, width=1)
        title = e.title
        while d.textlength(title, font=tf) > W - 2 * M - 180 and len(title) > 8:
            title = title[:-2].rstrip() + "…" if not title.endswith("…") else title[:-3].rstrip() + "…"
        sub = " · ".join(x for x in [_when(e).split(" · ")[0], (e.venue or "").split(",")[0]] if x)
        d.text((M + 130, y + row_h * 0.32), title, font=tf, fill=MAROON, anchor="lm")
        d.text((M + 130, y + row_h * 0.70), sub, font=sf, fill=INK, anchor="lm")
        y += row_h + 12
    _date_pill(img, H - 140, f"{CUE} for the details  »")
    ImageDraw.Draw(img).text((W / 2, H - 52), FOLLOW, font=follow_font(32), fill=MAROON, anchor="mm")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


def render_group_cover(title: str, kicker: str, date_text: str, out_path: Path, photo, items,
                       kind="event", credit=None, counter="") -> Path:
    """Cover slide of a same-day group carousel (e.g. Boxing Day Sales)."""
    img = _base(photo)
    f, lines = _title_lines(title, max_lines=2, start=76)
    y_end = 168 + len(lines) * int(f.size * 1.12) + 64
    _fade_top(img, y_end + 150)
    _header(img, kicker, counter)
    y = _title(img, 168, f, lines)
    _date_pill(img, y + 16, date_text)
    places = {_area(e) or _short_venue(e) for e in items}
    if kind == "deal":
        pct = [int(x) for e in items for x in re.findall(r"(\d+)% off", e.price or "", re.I)]
        _offer_badge(img, f"Up to {max(pct)}% off" if pct else "")
    word = {"deal": "sales", "movie": "movies"}.get(kind, "picks")
    icon_kind = {"deal": "tag", "movie": "ticket"}.get(kind, "star")
    _info_bar(img, [(icon_kind, f"{len(items)} {word} inside"),
                    ("pin", f"{len(places)} suburbs" if len(places) > 1 else (next(iter(places)) or "Melbourne")),
                    ("star", f"{CUE} for details")])
    _credit(img, credit)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


# --- which design is used -------------------------------------------------------------
_need = [f for f in ("LilitaOne-Regular.ttf", "Knewave-Regular.ttf", "Baloo2.ttf") if not (FONTS / f).exists()]
if config.DESIGN == "bright" and _need:
    print(f"Bright design is off until these are in assets/fonts: {', '.join(_need)}")
elif config.DESIGN == "bright":
    from .bright import render_cover, render_event, render_group_cover, render_list  # noqa: E402,F811
