"""Animated Reels that describe events with text on screen:

- event_reel(): one event, about 18 s. Photo with a slow zoom, date and headline
  slide in, then a panel fills line by line (why go, when, where, price), then a
  Melbourne Masala end card.
- weekend_reel(): the weekend walkthrough, about 30 s. Intro, then each event for
  about 3 s with crossfades, then the end card.

Frames are drawn with OpenCV/numpy and piped straight into ffmpeg with the music."""
import math
import subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import config
from .bold import date_line
from .events import Event
from .poster import CREAM, MAROON, SAFFRON, _font, _wrap
from .video import _ffmpeg

W, H, FPS = 1080, 1920, 30
M = 80
HEADER = 120
GOLD = (246, 179, 76)
WHITE = (255, 255, 255)
SHADE = np.array([34, 5, 13], np.float32)
PANEL = (52, 9, 20)
XFADE = 0.35
_probe = ImageDraw.Draw(Image.new("L", (1, 1)))


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


# --- drawing helpers ----------------------------------------------------------

def sprite(text, font, fill, shadow=0.55):
    """Text as an RGBA numpy array with a soft shadow, cropped to its ink."""
    l, t, r, b = font.getbbox(text)
    pad = 24
    img = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.text((pad - l, pad - t), text, font=font, fill=fill)
    if shadow:
        a = img.getchannel("A").filter(ImageFilter.GaussianBlur(6))
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sh.putalpha(a.point(lambda v: int(v * shadow)))
        base = Image.new("RGBA", img.size, (0, 0, 0, 0))
        base.alpha_composite(sh, (0, 3))
        base.alpha_composite(img)
        img = base
    return np.array(img), pad


def blend(frame, spr, x, y, alpha=1.0):
    """Alpha-blend an RGBA sprite onto an RGB uint8 frame (in place)."""
    if alpha <= 0:
        return
    h, w = spr.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    s = spr[y0 - y:y1 - y, x0 - x:x1 - x]
    a = s[..., 3:4].astype(np.float32) * (alpha / 255.0)
    roi = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = (roi * (1 - a) + s[..., :3].astype(np.float32) * a).astype(np.uint8)


def rounded_panel(w, h, color, opacity, radius=28):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius,
                                          fill=color + (int(255 * opacity),))
    return np.array(img)


def cover_big(photo: Image.Image, zoom=1.12):
    """The photo cover-cropped to (W, H) * zoom, as RGB uint8."""
    bw, bh = int(W * zoom), int(H * zoom)
    p = photo.convert("RGB")
    s = max(bw / p.width, bh / p.height)
    p = p.resize((max(bw, round(p.width * s)), max(bh, round(p.height * s))), Image.LANCZOS)
    left, top = (p.width - bw) // 2, (p.height - bh) // 3
    return np.array(p.crop((left, top, left + bw, top + bh)))


def zoom_frame(big, p):
    """Slow push-in: crop from the full big image down to 1/1.1 of it."""
    bh, bw = big.shape[:2]
    z = 1 + 0.10 * ease(p) if p < 1 else 1.10
    cw, ch = bw / z, bh / z
    x0, y0 = (bw - cw) / 2, (bh - ch) / 2
    M_ = np.array([[W / cw, 0, -x0 * W / cw], [0, H / ch, -y0 * H / ch]], np.float32)
    return cv2.warpAffine(big, M_, (W, H), flags=cv2.INTER_LINEAR)


def top_fade(solid_to, clear_at, strength=0.93):
    ys = np.arange(H, dtype=np.float32)
    a = np.clip((clear_at - ys) / max(1, clear_at - solid_to), 0, 1)
    a = a * a * (3 - 2 * a)
    a = np.where(ys < solid_to, 1.0, a) * strength
    a = a[:, None, None]
    return (1 - a).astype(np.float32), (SHADE * a).astype(np.float32)


def apply_fade(frame, fade):
    keep, add = fade
    return (frame.astype(np.float32) * keep + add).astype(np.uint8)


_HEADER = None


def header_sprite():
    global _HEADER
    if _HEADER is None:
        img = Image.new("RGBA", (W, HEADER), _hex(MAROON) + (255,))
        d = ImageDraw.Draw(img)
        f = _font("Poppins-SemiBold.ttf", 34)
        x = M
        for ch in "MELBOURNE MASALA":
            d.text((x, 38), ch, font=f, fill=CREAM)
            x += d.textlength(ch, font=f) + 7
        hf = _font("Poppins-Regular.ttf", 28)
        hw = d.textlength(config.IG_HANDLE, font=hf)
        d.text((W - M - hw, 44), config.IG_HANDLE, font=hf, fill="#E9D7C2")
        _HEADER = np.array(img)
    return _HEADER


class Item:
    """A sprite that slides up and fades in at time `at` (seconds into its scene)."""

    def __init__(self, spr, x, y, at, rise=34, dur=0.45):
        self.spr, self.pad = spr
        self.x, self.y, self.at, self.rise, self.dur = x, y, at, rise, dur

    def draw(self, frame, t, fade_out=1.0):
        p = ease((t - self.at) / self.dur)
        if p > 0:
            blend(frame, self.spr, self.x - self.pad, int(self.y - self.pad + (1 - p) * self.rise),
                  p * fade_out)


def _text_items(x, y, lines, font, color, at, step, gap):
    """Lines placed by their visible cap height; returns (items, y below)."""
    items = []
    cap_top, cap_bottom = font.getbbox("H")[1], font.getbbox("H")[3]
    for i, line in enumerate(lines):
        items.append(Item(sprite(line, font, color), x, y, at + i * step))
        y += (cap_bottom - cap_top) + gap
    return items, y


def _headline_lines(text, max_w, max_h=520):
    text = text.upper()
    for size in range(150, 71, -6):
        f = _font("Anton-Regular.ttf", size)
        lines = _wrap(_probe, text, f, max_w)
        if len(lines) <= 3 and all(_probe.textlength(l, font=f) <= max_w for l in lines) \
                and len(lines) * size * 1.0 <= max_h:
            return f, lines
    f = _font("Anton-Regular.ttf", 72)
    return f, _wrap(_probe, text, f, max_w)[:3]


# --- scenes -------------------------------------------------------------------

class Scene:
    duration = 3.0

    def frame(self, t):
        raise NotImplementedError


class EventScene(Scene):
    """Photo + date + headline (+ optional details panel)."""

    def __init__(self, e: Event, photo, duration, lines=None, panel=False, counter=""):
        self.duration = duration
        self.big = cover_big(photo)
        max_w = W - 2 * M - 40
        y = HEADER + 70
        items = []
        dl = date_line(e)
        if counter:
            cs = sprite(counter, _font("Poppins-SemiBold.ttf", 30), "#F2EBE3")
            items.append(Item(cs, W - M - cs[0].shape[1] + 2 * cs[1], HEADER + 34, 0.1, rise=0))
        if dl:
            more, y = _text_items(M, y, [dl], _font("Anton-Regular.ttf", 64), GOLD, 0.25, 0, 44)
            items += more
        hf, hl = _headline_lines(e.title or "Melbourne Masala", max_w)
        more, y = _text_items(M - 4, y, hl, hf, WHITE, 0.5, 0.14, int(hf.size * 0.1))
        items += more
        y += 40
        if not panel:  # walkthrough: venue and time/price under the headline
            info = [x for x in [e.venue, " · ".join(v for v in [e.time, e.price] if v)] if x]
            lines_ = [l for x in info for l in _wrap(_probe, x, _font("Poppins-SemiBold.ttf", 42), max_w)[:2]]
            more, y = _text_items(M, y, lines_, _font("Poppins-SemiBold.ttf", 42), WHITE, 0.9, 0.18, 30)
            items += more
        self.fade = top_fade(solid_to=max(HEADER + 150, y - 160), clear_at=y + 260)
        self.items = items
        self.panel_items, self.panel = [], None
        if panel:
            self._build_panel(e, lines or [])

    def _build_panel(self, e, why):
        pw = W - 2 * 60
        inner = pw - 2 * 48
        label_f = _font("Anton-Regular.ttf", 34)
        val_f = _font("Poppins-SemiBold.ttf", 42)
        why_f = _font("Poppins-SemiBold.ttf", 44)
        rows = []
        for w_ in why[:2]:
            rows.append(("", _wrap(_probe, w_, why_f, inner)[:2], why_f))
        when = " · ".join(x for x in [e.pretty_date() if not e.end_date else date_line(e).title(),
                                      e.time] if x)
        for label, value in [("WHEN", when), ("WHERE", e.venue), ("PRICE", e.price)]:
            if value:
                rows.append((label, _wrap(_probe, value, val_f, inner)[:2], val_f))
        # measure
        h = 52
        for label, vals, f in rows:
            cap = f.getbbox("H")[3] - f.getbbox("H")[1]
            h += (label_f.getbbox("H")[3] - label_f.getbbox("H")[1] + 18 if label else 0)
            h += len(vals) * (cap + 26) + 26
        h += 26
        bottom = 1450
        top = bottom - h
        self.panel = (rounded_panel(pw, h, PANEL, 0.88), 60, top)
        y = top + 52
        at = 3.3
        for label, vals, f in rows:
            if label:
                more, y = _text_items(60 + 48, y, [label], label_f, GOLD, at, 0, 18)
                self.panel_items += more
            more, y = _text_items(60 + 48, y, vals, f, WHITE, at + (0.2 if label else 0), 0.15, 26)
            self.panel_items += more
            y += 26
            at += 1.3

    def frame(self, t):
        f = zoom_frame(self.big, t / self.duration)
        f = apply_fade(f, self.fade)
        for it in self.items:
            it.draw(f, t)
        if self.panel is not None:
            spr, x, y = self.panel
            p = ease((t - 2.9) / 0.5)
            if p > 0:
                blend(f, spr, x, int(y + (1 - p) * 60), p)
            for it in self.panel_items:
                it.draw(f, t)
        blend(f, header_sprite(), 0, 0)
        return f


class IntroScene(Scene):
    def __init__(self, date_text, photo, count, duration=3.2):
        self.duration = duration
        self.big = cover_big(photo)
        y = HEADER + 80
        badge_f = _font("Anton-Regular.ttf", 46)
        label = "WEEKEND GUIDE"
        bw = int(_probe.textlength(label, font=badge_f)) + 48
        bimg = Image.new("RGBA", (bw, 76), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bimg)
        bd.rounded_rectangle([0, 0, bw - 1, 75], radius=12, fill=_hex(SAFFRON) + (255,))
        bd.text((24, 8), label, font=badge_f, fill=MAROON)
        items = [Item((np.array(bimg), 0), M, y, 0.15)]
        y += 120
        more, y = _text_items(M, y, [date_text.upper()], _font("Anton-Regular.ttf", 70), GOLD, 0.35, 0, 44)
        items += more
        more, y = _text_items(M - 4, y, ["WHAT'S ON IN"], _font("Anton-Regular.ttf", 128), WHITE, 0.6, 0, 26)
        items += more
        size = 280
        while _probe.textlength("MELBOURNE", font=_font("Anton-Regular.ttf", size)) > W - 2 * M and size > 120:
            size -= 4
        more, y = _text_items(M - 8, y, ["MELBOURNE"], _font("Anton-Regular.ttf", size), WHITE, 0.8, 0, 26)
        items += more
        more, y = _text_items(M - 4, y, ["THIS WEEKEND"], _font("Anton-Regular.ttf", 128), WHITE, 1.0, 0, 44)
        items += more
        more, y = _text_items(M, y, [f"{count} picks for you"], _font("Poppins-SemiBold.ttf", 44), WHITE, 1.4, 0, 20)
        items += more
        self.items = items
        self.fade = top_fade(solid_to=y - 200, clear_at=y + 280)

    def frame(self, t):
        f = apply_fade(zoom_frame(self.big, t / self.duration), self.fade)
        for it in self.items:
            it.draw(f, t)
        blend(f, header_sprite(), 0, 0)
        return f


class EndCard(Scene):
    def __init__(self, duration=3.0, line="Your desi guide to what's on in Melbourne"):
        self.duration = duration
        bg = np.zeros((H, W, 3), np.uint8)
        bg[:] = _hex(MAROON)
        # dotted ring logo
        ring = Image.new("RGBA", (360, 360), (0, 0, 0, 0))
        d = ImageDraw.Draw(ring)
        for i in range(24):
            a = math.radians(i * 15)
            x, y = 180 + 150 * math.cos(a), 180 + 150 * math.sin(a)
            d.ellipse([x - 9, y - 9, x + 9, y + 9], fill=_hex(SAFFRON) + (255,))
        d.ellipse([180 - 34, 180 - 34, 180 + 34, 180 + 34], fill=_hex(SAFFRON) + (255,))
        self.bg = bg
        items = [Item((np.array(ring), 0), (W - 360) // 2, 430, 0.1, rise=0, dur=0.6)]
        big = _font("Anton-Regular.ttf", 150)
        for i, word in enumerate(["MELBOURNE", "MASALA"]):
            spr = sprite(word, big, WHITE if i == 0 else SAFFRON, shadow=0)
            items.append(Item(spr, (W - spr[0].shape[1]) // 2 + spr[1], 860 + i * 170, 0.35 + 0.15 * i))
        sub = sprite(line, _font("Poppins-Regular.ttf", 40), CREAM, shadow=0)
        items.append(Item(sub, (W - sub[0].shape[1]) // 2 + sub[1], 1240, 0.8))
        hd = sprite(f"Follow {config.IG_HANDLE}", _font("Poppins-SemiBold.ttf", 48), WHITE, shadow=0)
        items.append(Item(hd, (W - hd[0].shape[1]) // 2 + hd[1], 1330, 1.0))
        self.items = items

    def frame(self, t):
        f = self.bg.copy()
        for it in self.items:
            it.draw(f, t)
        return f


# --- writing the video --------------------------------------------------------

def _timeline(scenes):
    starts, t = [], 0.0
    for i, s in enumerate(scenes):
        starts.append(t)
        t += s.duration - (XFADE if i < len(scenes) - 1 else 0)
    return starts, t


def write(scenes, music: Path, out_mp4: Path) -> Path:
    starts, total = _timeline(scenes)
    n = int(total * FPS)
    af = f"afade=t=in:st=0:d=0.8,afade=t=out:st={max(0, total - 1.8):.2f}:d=1.8"
    cmd = [_ffmpeg(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", str(music), "-af", af, "-t", f"{total:.2f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
           "-movflags", "+faststart", "-shortest", str(out_mp4)]
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for k in range(n):
            t = k / FPS
            active = [i for i, s in enumerate(scenes) if starts[i] <= t < starts[i] + scenes[i].duration]
            if not active:
                active = [len(scenes) - 1]
            i = active[-1]
            f = scenes[i].frame(t - starts[i])
            if len(active) > 1:  # crossfade from the previous scene
                j = active[-2]
                w = ease((t - starts[i]) / XFADE)
                prev = scenes[j].frame(t - starts[j])
                f = cv2.addWeighted(f, w, prev, 1 - w, 0)
            proc.stdin.write(f.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode:
        raise RuntimeError("ffmpeg could not write the Reel")
    return out_mp4


def total_seconds(scenes):
    return _timeline(scenes)[1]


def event_reel(e: Event, photo, why_lines, music_for_seconds, out_mp4: Path):
    """music_for_seconds(seconds) -> audio path. Returns the mp4 path."""
    scenes = [EventScene(e, photo, 14.5, lines=why_lines, panel=True), EndCard(3.4)]
    return write(scenes, music_for_seconds(total_seconds(scenes) + 1), out_mp4)


def weekend_reel(date_text, cover_photo, events_photos, music_for_seconds, out_mp4: Path):
    """events_photos: [(Event, photo)]"""
    n = len(events_photos)
    scenes = [IntroScene(date_text, cover_photo, n)]
    scenes += [EventScene(e, p, 3.0, counter=f"{i}/{n}") for i, (e, p) in enumerate(events_photos, 1)]
    scenes.append(EndCard(3.0))
    return write(scenes, music_for_seconds(total_seconds(scenes) + 1), out_mp4)
