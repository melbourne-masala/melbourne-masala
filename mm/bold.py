"""The 'bold' Melbourne Masala look: a real Melbourne photo filling the post, a deep
maroon fade at the top, a big condensed headline, then venue and time/price.
Used for single event posts and for the weekend carousel slides."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import config
from .events import Event
from .poster import (CREAM, MAROON, SAFFRON, _cover, _font, _spaced, _wrap)

W, H = 1080, 1350
M = 80                      # side margin
HEADER = 96
SHADE = (34, 5, 13)         # deep maroon used for the fade
GOLD = "#F6B34C"
WHITE = "#FFFFFF"


def _anton(size):
    return _font("Anton-Regular.ttf", size)


def _poppins(size, weight="SemiBold"):
    return _font(f"Poppins-{weight}.ttf", size)


def date_line(e: Event) -> str:
    d, last = e.event_date, e.last_date
    if not d:
        return ""
    if last and last != d:
        if last.month == d.month:
            return f"{d.day}–{last.day} {d.strftime('%B').upper()}"
        return f"{d.day} {d.strftime('%b').upper()} – {last.day} {last.strftime('%b').upper()}"
    return d.strftime("%a %-d %B").upper()


def _fit_headline(draw, text, max_w, max_lines=3, start=170, smallest=78, max_h=None):
    text = text.upper()
    for size in range(start, smallest - 1, -6):
        font = _anton(size)
        lines = _wrap(draw, text, font, max_w)
        line_h = int(size * 1.02)
        if len(lines) <= max_lines and all(draw.textlength(l, font=font) <= max_w for l in lines) \
                and (max_h is None or len(lines) * line_h <= max_h):
            return font, lines, line_h
    font = _anton(smallest)
    lines = _wrap(draw, text, font, max_w)[:max_lines]
    return font, lines, int(smallest * 1.02)


def _fade(img, top, solid_to, clear_at):
    """Maroon at the top, solid until solid_to, then easing to clear at clear_at."""
    ys = np.arange(H, dtype=np.float32)
    a = np.clip((clear_at - ys) / max(1, clear_at - solid_to), 0, 1)
    a = a * a * (3 - 2 * a)                                    # smoothstep
    a = np.where(ys < solid_to, 1.0, a) * 0.93
    a[:top] = 0
    alpha = (np.repeat(a[:, None], W, axis=1) * 255).astype(np.uint8)
    layer = Image.new("RGBA", (W, H), SHADE + (0,))
    layer.putalpha(Image.fromarray(alpha, "L"))
    img.alpha_composite(layer)


class _Text:
    """Collects text so it can be drawn with one soft shadow underneath."""

    def __init__(self):
        self.items = []

    def add(self, xy, text, font, fill, spacing=0):
        self.items.append((xy, text, font, fill, spacing))

    def line(self, x, y, text, font, fill, gap):
        """Place a line so its visible top sits at y; returns the y below it plus gap."""
        top, bottom = font.getbbox("H")[1], font.getbbox("H")[3]
        self.add((x, y - top), text, font, fill)
        return y + (bottom - top) + gap

    def draw(self, img):
        mask = Image.new("L", (W, H), 0)
        md = ImageDraw.Draw(mask)
        for (x, y), text, font, _, spacing in self.items:
            if spacing:
                _spaced(md, (x, y + 4), text, font, 255, spacing)
            else:
                md.text((x, y + 4), text, font=font, fill=255)
        small = mask.resize((W // 4, H // 4)).filter(ImageFilter.GaussianBlur(3))
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        shadow.putalpha(small.resize((W, H)).point(lambda v: int(v * 0.55)))
        img.alpha_composite(shadow)
        d = ImageDraw.Draw(img)
        for (x, y), text, font, fill, spacing in self.items:
            if spacing:
                _spaced(d, (x, y), text, font, fill, spacing)
            else:
                d.text((x, y), text, font=font, fill=fill)


def _header(img):
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, HEADER], fill=MAROON)
    _spaced(d, (M, 30), "MELBOURNE MASALA", _poppins(30), CREAM, 7)
    hw = d.textlength(config.IG_HANDLE, font=_poppins(24, "Regular"))
    d.text((W - M - hw, 36), config.IG_HANDLE, font=_poppins(24, "Regular"), fill="#E9D7C2")


def _credit(text_layer, credit):
    if credit and credit.get("name"):
        f = _poppins(20, "Regular")
        t = f"Photo: {credit['name']} / {credit.get('site', 'Pixabay')}"
        w = ImageDraw.Draw(Image.new("L", (1, 1))).textlength(t, font=f)
        text_layer.add((W - M - w, H - 46), t, f, "#F2EBE3")


def render_event(e: Event, out_path: Path, photo, credit=None) -> Path:
    img = _cover(photo, W, H).convert("RGBA")
    probe = ImageDraw.Draw(img)
    max_w = W - 2 * M

    date_font, info_font = _anton(62), _poppins(40)
    info = [x for x in [e.venue, " · ".join(v for v in [e.time, e.price] if v)] if x]
    info_lines = [l for x in info for l in _wrap(probe, x, info_font, max_w)[:2]]
    head_font, head, head_h = _fit_headline(probe, e.title or "Melbourne Masala", max_w,
                                            max_h=470)

    y = HEADER + 60
    layer = _Text()
    badge = None
    if e.category == "deal":  # a saffron "DEAL ALERT" tag above the date
        bf = _anton(44)
        bw = probe.textlength("DEAL ALERT", font=bf) + 44
        badge = (M, y, M + bw, y + 70, bf)
        y += 112
    dl = date_line(e)
    if dl:
        y = layer.line(M, y, dl, date_font, GOLD, gap=40)
    for i, line in enumerate(head):
        y = layer.line(M - 4, y, line, head_font, WHITE,
                       gap=int(head_font.size * 0.1) if i < len(head) - 1 else 46)
    for line in info_lines:
        y = layer.line(M, y, line, info_font, WHITE, gap=28)

    _fade(img, HEADER, solid_to=max(HEADER + 120, y - 120), clear_at=y + 260)
    _credit(layer, credit)
    layer.draw(img)
    if badge:
        d = ImageDraw.Draw(img)
        d.rounded_rectangle(badge[:4], radius=10, fill=SAFFRON)
        d.text((badge[0] + 22, badge[1] + 6), "DEAL ALERT", font=badge[4], fill=MAROON)
    _header(img)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


def render_cover(date_text: str, out_path: Path, photo, credit=None, count: int = 0) -> Path:
    """Weekend roundup cover: WHAT'S ON IN / MELBOURNE / THIS WEEKEND."""
    img = _cover(photo, W, H).convert("RGBA")
    probe = ImageDraw.Draw(img)
    layer = _Text()
    y = HEADER + 60

    # Badge
    badge_font = _anton(44)
    label = "WEEKEND GUIDE"
    bw = probe.textlength(label, font=badge_font) + 44
    badge = (M, y, M + bw, y + 70)
    y += 112

    y = layer.line(M, y, date_text.upper(), _anton(64), GOLD, gap=40)
    y = layer.line(M - 4, y, "WHAT'S ON IN", _anton(118), WHITE, gap=22)
    size = 260
    while probe.textlength("MELBOURNE", font=_anton(size)) > W - 2 * M + 8 and size > 120:
        size -= 4
    y = layer.line(M - 8, y, "MELBOURNE", _anton(size), WHITE, gap=22)
    y = layer.line(M - 4, y, "THIS WEEKEND", _anton(118), WHITE, gap=34)
    if count:
        y = layer.line(M, y, f"{count} picks for you · swipe to see them all", _poppins(36), WHITE, gap=10)

    _fade(img, HEADER, solid_to=y - 160, clear_at=y + 240)
    _credit(layer, credit)
    layer.draw(img)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(badge, radius=10, fill=SAFFRON)
    d.text((badge[0] + 22, badge[1] + 6), label, font=badge_font, fill=MAROON)
    _header(img)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path
