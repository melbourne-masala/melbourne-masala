"""Draw the 1080x1350 (4:5 portrait) post image in the Melbourne Masala style."""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import config
from .events import Event

W, H = 1080, 1350
MARGIN = 80
CREAM = "#FFF4E0"
MAROON = "#4A0E1C"
SAFFRON = "#E8891A"
LABEL = "#8A3B12"  # burnt orange that stays readable on cream


def _font(name, size):
    return ImageFont.truetype(str(config.FONTS_DIR / name), size)


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _ink_on(bg):
    r, g, b = (v / 255 for v in _hex(bg))
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return MAROON if lum > 0.45 else "#FFFFFF"


def _spaced(draw, xy, text, font, fill, spacing):
    """Draw text with extra letter spacing; returns the width drawn."""
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + spacing
    return x - xy[0] - spacing


def _spaced_width(draw, text, font, spacing):
    return sum(draw.textlength(ch, font=font) for ch in text) + spacing * (len(text) - 1)


def _wrap(draw, text, font, max_w):
    words, lines, line = text.split(), [], ""
    for w in words:
        trial = f"{line} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w or not line:
            line = trial
        else:
            lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def _fit_title(draw, text, max_w, max_h, max_lines=4):
    for size in range(112, 47, -4):
        font = _font("YesevaOne-Regular.ttf", size)
        lines = _wrap(draw, text, font, max_w)
        line_h = int(size * 1.12)
        too_wide = any(draw.textlength(l, font=font) > max_w for l in lines)
        if len(lines) <= max_lines and len(lines) * line_h <= max_h and not too_wide:
            return font, lines, line_h
    font = _font("YesevaOne-Regular.ttf", 48)
    lines = _wrap(draw, text, font, max_w)[:max_lines]
    lines[-1] = lines[-1].rstrip(".,") + "…"
    return font, lines, int(48 * 1.12)


def _dotted_ring(img, cx, cy, r, color, dot_r, gap_deg, alpha):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rgb = _hex(color)
    a = 0.0
    while a < 360:
        x = cx + r * math.cos(math.radians(a))
        y = cy + r * math.sin(math.radians(a))
        d.ellipse([x - dot_r, y - dot_r, x + dot_r, y + dot_r], fill=rgb + (alpha,))
        a += gap_deg
    d.ellipse([cx - r + 34, cy - r + 34, cx + r - 34, cy + r - 34],
              outline=rgb + (alpha,), width=3)
    img.alpha_composite(layer)


def render(e: Event, out_path: Path) -> Path:
    label, accent = config.category_info(e.category)
    img = Image.new("RGBA", (W, H), CREAM)

    # Decorative rangoli ring, faint, off the right edge.
    _dotted_ring(img, W + 40, 700, 300, accent, 9, 7, 70)

    d = ImageDraw.Draw(img)

    # Header band with the wordmark.
    d.rectangle([0, 0, W, 132], fill=MAROON)
    _spaced(d, (MARGIN, 46), "MELBOURNE MASALA", _font("Poppins-SemiBold.ttf", 34), CREAM, 7)
    hx, hy = W - MARGIN - 20, 66
    for i in range(12):
        a = math.radians(i * 30)
        x, y = hx + 26 * math.cos(a), hy + 26 * math.sin(a)
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=SAFFRON)
    d.ellipse([hx - 9, hy - 9, hx + 9, hy + 9], fill=SAFFRON)

    # Category chip.
    chip_font = _font("Poppins-SemiBold.ttf", 28)
    chip_w = _spaced_width(d, label, chip_font, 4) + 56
    d.rounded_rectangle([MARGIN, 190, MARGIN + chip_w, 252], radius=31, fill=accent)
    _spaced(d, (MARGIN + 28, 201), label, chip_font, _ink_on(accent), 4)

    # Work out how much room the details need, then give the title the rest.
    max_w = W - 2 * MARGIN
    rows = [(k, v) for k, v in [("DATE", e.pretty_date()), ("TIME", e.time),
                                ("VENUE", e.venue), ("PRICE", e.price)] if v]
    label_font = _font("Poppins-SemiBold.ttf", 24)
    value_font = _font("Poppins-SemiBold.ttf", 40)
    footer_top = H - 140
    rows_h = sum(34 + len(_wrap(d, v, value_font, max_w)[:2]) * 52 + 22 for _, v in rows)
    title_room = min(470, footer_top - 20 - rows_h - 76 - 300)

    # Title.
    font, lines, line_h = _fit_title(d, e.title or "Melbourne Masala", max_w, max(title_room, 110))
    y = 300
    for line in lines:
        d.text((MARGIN, y), line, font=font, fill=MAROON)
        y += line_h
    y += 26
    d.rounded_rectangle([MARGIN, y, MARGIN + 120, y + 10], radius=5, fill=accent)
    y += 50

    # Details rows (only the ones we have).
    if rows:
        for key, value in rows:
            v_lines = _wrap(d, value, value_font, max_w)[:2]
            needed = 34 + len(v_lines) * 52 + 22
            if y + needed > footer_top - 20:
                break
            _spaced(d, (MARGIN, y), key, label_font, LABEL, 5)
            y += 34
            for vl in v_lines:
                d.text((MARGIN, y), vl, font=value_font, fill=MAROON)
                y += 52
            y += 22
    elif e.details:
        body_font = _font("Poppins-Regular.ttf", 40)
        for bl in _wrap(d, e.details, body_font, max_w)[:6]:
            if y + 56 > footer_top - 20:
                break
            d.text((MARGIN, y), bl, font=body_font, fill=MAROON)
            y += 56

    # Footer band.
    d.rectangle([0, footer_top, W, H], fill=accent)
    ink = _ink_on(accent)
    foot_font = _font("Poppins-SemiBold.ttf", 32)
    note = "Follow for what's on" if e.category == "welcome" else "Tickets & details in caption"
    d.text((MARGIN, footer_top + 50), note, font=foot_font, fill=ink)
    handle_w = d.textlength(config.IG_HANDLE, font=foot_font)
    d.text((W - MARGIN - handle_w, footer_top + 50), config.IG_HANDLE, font=foot_font, fill=ink)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92, optimize=True)
    return out_path


# --- Photo version ---------------------------------------------------------

PANEL = (42, 6, 16)           # deep maroon behind the text
SOFT_CREAM = "#FFF4E0"
GOLD = "#F2A33A"              # labels on the dark panel


def _cover(photo, w, h):
    """Scale and centre-crop the photo to fill w x h."""
    scale = max(w / photo.width, h / photo.height)
    resized = photo.resize((max(w, round(photo.width * scale)), max(h, round(photo.height * scale))),
                           Image.LANCZOS)
    left = (resized.width - w) // 2
    top = (resized.height - h) // 3  # keep a little more of the top (skylines, stages)
    return resized.crop((left, top, left + w, top + h))


def render_with_photo(e: Event, out_path: Path, photo, credit=None) -> Path:
    label, accent = config.category_info(e.category)
    img = _cover(photo, W, H).convert("RGBA")
    d = ImageDraw.Draw(img)
    max_w = W - 2 * MARGIN
    footer_top = H - 140

    # Details: date and time share a line to leave more room for the photo.
    when = " · ".join(x for x in [e.pretty_date(), e.time] if x)
    rows = [(k, v) for k, v in [("WHEN", when), ("WHERE", e.venue), ("PRICE", e.price)] if v]
    label_font = _font("Poppins-SemiBold.ttf", 24)
    value_font = _font("Poppins-SemiBold.ttf", 38)
    row_lines = [(k, _wrap(d, v, value_font, max_w)[:2]) for k, v in rows]
    rows_h = sum(32 + len(ls) * 50 + 18 for _, ls in row_lines)
    if not rows and e.details:
        body_font = _font("Poppins-Regular.ttf", 36)
        body = _wrap(d, e.details, body_font, max_w)[:4]
        rows_h = len(body) * 50
    fixed = 56 + 26 + 10 + 40 + rows_h + 36       # padding, divider and details
    title_room = max(120, min(280, footer_top - 600 - fixed))
    font, lines, line_h = _fit_title(d, e.title or "Melbourne Masala", max_w, title_room, max_lines=3)
    panel_top = footer_top - (fixed + len(lines) * line_h)

    # Dark panel over the lower part of the photo.
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(overlay).rectangle([0, panel_top, W, footer_top], fill=PANEL + (226,))
    img.alpha_composite(overlay)
    d = ImageDraw.Draw(img)

    # Header band.
    d.rectangle([0, 0, W, 132], fill=MAROON)
    _spaced(d, (MARGIN, 46), "MELBOURNE MASALA", _font("Poppins-SemiBold.ttf", 34), CREAM, 7)
    hx, hy = W - MARGIN - 20, 66
    for i in range(12):
        a = math.radians(i * 30)
        x, y = hx + 26 * math.cos(a), hy + 26 * math.sin(a)
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=SAFFRON)
    d.ellipse([hx - 9, hy - 9, hx + 9, hy + 9], fill=SAFFRON)

    # Category chip sits on the photo, just above the panel.
    chip_font = _font("Poppins-SemiBold.ttf", 28)
    chip_w = _spaced_width(d, label, chip_font, 4) + 56
    cy = panel_top - 86
    d.rounded_rectangle([MARGIN, cy, MARGIN + chip_w, cy + 62], radius=31, fill=accent)
    _spaced(d, (MARGIN + 28, cy + 11), label, chip_font, _ink_on(accent), 4)

    # Title and details on the panel.
    y = panel_top + 56
    for line in lines:
        d.text((MARGIN, y), line, font=font, fill=SOFT_CREAM)
        y += line_h
    y += 26
    divider = accent if _ink_on(accent) == MAROON else SAFFRON  # dark colours vanish on the panel
    d.rounded_rectangle([MARGIN, y, MARGIN + 120, y + 10], radius=5, fill=divider)
    y += 50
    if rows:
        for key, v_lines in row_lines:
            _spaced(d, (MARGIN, y), key, label_font, GOLD, 5)
            y += 32
            for vl in v_lines:
                d.text((MARGIN, y), vl, font=value_font, fill=SOFT_CREAM)
                y += 50
            y += 18
    elif e.details:
        for bl in body:
            d.text((MARGIN, y), bl, font=body_font, fill=SOFT_CREAM)
            y += 50

    # Photo credit, small, top right of the panel.
    if credit and credit.get("name"):
        cf = _font("Poppins-Regular.ttf", 20)
        text = f"Photo: {credit['name']} / {credit.get('site', 'Pixabay')}"
        tw = d.textlength(text, font=cf)
        d.text((W - MARGIN - tw, panel_top + 18), text, font=cf, fill="#D9C7B0")

    # Footer band.
    d.rectangle([0, footer_top, W, H], fill=accent)
    ink = _ink_on(accent)
    foot_font = _font("Poppins-SemiBold.ttf", 32)
    note = "Follow for what's on" if e.category == "welcome" else "Tickets & details in caption"
    d.text((MARGIN, footer_top + 50), note, font=foot_font, fill=ink)
    handle_w = d.textlength(config.IG_HANDLE, font=foot_font)
    d.text((W - MARGIN - handle_w, footer_top + 50), config.IG_HANDLE, font=foot_font, fill=ink)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, "JPEG", quality=92, optimize=True)
    return out_path
