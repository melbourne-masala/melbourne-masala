"""Turn a finished post image into:
- a Reel: a 9:16 video with a slow zoom and soft music, and
- a Story image: the post on a 9:16 background.

Music: by default a new soft instrumental is composed for every post (mm/music.py).
If you add your own royalty-free tracks to assets/music/ (or a category sub-folder
like assets/music/temple/), those are used instead."""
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


def music_for(category: str, key: str, seconds: int, workdir: Path):
    """(audio file, description): your own track if you added any, else a newly composed piece."""
    own = pick_music(category, key)
    if own:
        return own, own.name
    from .music import compose
    out = workdir / f"{key}-music.wav"
    info = compose(key, category, seconds, out)
    desc = f"composed: raga {info['raga'].title()}, {info['instrument']}, {info['bpm']} bpm" \
           + (", soft tabla" if info["tabla"] else "")
    return out, desc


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


def make_slideshow(slides, music: Path, out_mp4: Path, per_slide: float = 2.8) -> Path:
    """A 9:16 Story video: each slide shown in turn, with music faded in and out."""
    work = out_mp4.parent / (out_mp4.stem + "-frames")
    work.mkdir(parents=True, exist_ok=True)
    listing = []
    for i, s in enumerate(slides):
        f = work / f"{i:02d}.jpg"
        _tall_frame(Path(s)).save(f, "JPEG", quality=92)
        listing += [f"file '{f.name}'", f"duration {per_slide}"]
    listing.append(f"file '{len(slides) - 1:02d}.jpg'")  # the last slide must be listed twice
    (work / "list.txt").write_text("\n".join(listing) + "\n")
    seconds = per_slide * len(slides)
    af = f"afade=t=in:st=0:d=0.8,afade=t=out:st={seconds - 1.5}:d=1.5"
    cmd = [_ffmpeg(), "-y", "-loglevel", "error",
           "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"), "-i", str(music),
           "-vf", "fps=30,format=yuv420p", "-af", af, "-t", f"{seconds:.2f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
           "-movflags", "+faststart", "-shortest", str(out_mp4)]
    subprocess.run(cmd, check=True)
    shutil.rmtree(work, ignore_errors=True)
    return out_mp4
