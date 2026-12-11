"""Turn a finished post image into:
- a Reel: a 9:16 video with a slow zoom and a music track, and
- a Story image: the post on a 9:16 background.

Music comes from MP3/M4A files you put in assets/music/ (royalty-free tracks, e.g.
from pixabay.com/music). Put tracks in a sub-folder named after a category
(assets/music/temple/, assets/music/comedy/ ...) to match moods; otherwise any
track in assets/music/ is used."""
import hashlib
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config

SW, SH = 1080, 1920
MUSIC_DIR = config.ROOT / "assets" / "music"
AUDIO_TYPES = {".mp3", ".m4a", ".aac", ".wav", ".ogg"}


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg  # bundled ffmpeg, installed from requirements.txt
    return imageio_ffmpeg.get_ffmpeg_exe()


def pick_music(category: str, key: str):
    """A track for this category (or any track), chosen steadily by event id."""
    if not MUSIC_DIR.exists():
        return None
    folder = MUSIC_DIR / (category or "other")
    tracks = sorted(p for p in folder.glob("*") if p.suffix.lower() in AUDIO_TYPES) \
        if folder.is_dir() else []
    if not tracks:
        tracks = sorted(p for p in MUSIC_DIR.rglob("*") if p.suffix.lower() in AUDIO_TYPES)
    if not tracks:
        return None
    n = int(hashlib.sha1(key.encode()).hexdigest(), 16)
    return tracks[n % len(tracks)]


def _tall_frame(post_jpg: Path, label: str | None = None, reel: bool = False) -> Image.Image:
    """The 4:5 post on a blurred, darkened copy of itself, 1080x1920. For Reels the
    post is smaller and higher, clear of Instagram's caption and buttons."""
    post = Image.open(post_jpg).convert("RGB")
    scale = max(SW / post.width, SH / post.height)
    bg = post.resize((round(post.width * scale), round(post.height * scale)), Image.LANCZOS)
    left, top = (bg.width - SW) // 2, (bg.height - SH) // 2
    bg = bg.crop((left, top, left + SW, top + SH)).filter(ImageFilter.GaussianBlur(40))
    bg = Image.blend(bg, Image.new("RGB", bg.size, (30, 4, 12)), 0.55)
    fw = 900 if reel else SW
    fg = post.resize((fw, round(post.height * fw / post.width)), Image.LANCZOS)
    y = 170 if reel else (SH - fg.height) // 2
    bg.paste(fg, ((SW - fw) // 2, y))
    if label:
        d = ImageDraw.Draw(bg)
        font = ImageFont.truetype(str(config.FONTS_DIR / "Poppins-SemiBold.ttf"), 38)
        w = d.textlength(label, font=font)
        d.text(((SW - w) / 2, y - 120), label, font=font, fill="#FFF4E0")
    return bg


def make_story_image(post_jpg: Path, out_jpg: Path) -> Path:
    frame = _tall_frame(post_jpg, label="NEW ON MELBOURNE MASALA")
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    frame.save(out_jpg, "JPEG", quality=92)
    return out_jpg


def make_reel(post_jpg: Path, music: Path, out_mp4: Path, seconds: int = 12) -> Path:
    """Slow zoom over the tall frame, music faded in and out. H.264 + AAC, 30 fps."""
    still = out_mp4.with_suffix(".frame.jpg")
    # Draw at 2x so the zoom moves smoothly.
    _tall_frame(post_jpg, reel=True).resize((SW * 2, SH * 2), Image.LANCZOS).save(still, "JPEG", quality=95)
    frames = seconds * 30
    vf = (f"zoompan=z='1+0.05*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
          f":d={frames}:s={SW}x{SH}:fps=30,format=yuv420p")
    af = f"afade=t=in:st=0:d=0.8,afade=t=out:st={seconds - 1.5}:d=1.5"
    cmd = [_ffmpeg(), "-y", "-loglevel", "error",
           "-loop", "1", "-i", str(still), "-i", str(music),
           "-vf", vf, "-af", af, "-t", str(seconds),
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-profile:v", "high",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
           "-movflags", "+faststart", "-shortest", str(out_mp4)]
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    still.unlink(missing_ok=True)
    return out_mp4
