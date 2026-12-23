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


BOLLYWOOD_WORDS = ("bollywood", "desi", "punjabi", "bhangra", "hindi", "sufi", "ghazal",
                   "qawwali", "garba", "dandiya", "mehfil", "dhol", "filmi", "tollywood")


def is_bollywood(e) -> bool:
    """Desi music events, plus any event whose title or details mention Bollywood-type music."""
    if (e.category or "").strip().lower() == "indian_music":
        return True
    text = f"{e.title} {e.details}".lower()
    return any(w in text for w in BOLLYWOOD_WORDS)


# Which music suits which events. Tracks go in assets/music/ and their file name
# starts with the mood: bollywood-dhol.mp3, devotional-flute.mp3, festive-dhol.mp3,
# fun-ukulele.mp3, sport-anthem.mp3, general-chill.mp3.
MOODS = {"bollywood": "bollywood", "indian_music": "bollywood", "temple": "devotional",
         "festival": "festive", "comedy": "fun", "cricket": "sport", "afl": "sport",
         "other": "general", "welcome": "general", "deal": "general"}
MOOD_NAMES = ("bollywood", "devotional", "festive", "fun", "sport", "general")


def mood_for(e) -> str:
    return "bollywood" if is_bollywood(e) else MOODS.get((e.category or "").lower(), "general")


def _mood_of_file(p: Path) -> str:
    for part in (p.parent.name.lower(), p.stem.lower().replace("_", "-").split("-")[0]):
        if part in MOOD_NAMES:
            return part
    return "general"


def own_tracks(mood: str | None = None):
    """Your royalty-free tracks in assets/music/, optionally only those for one mood."""
    if not MUSIC_DIR.exists():
        return []
    tracks = sorted(p for p in MUSIC_DIR.rglob("*") if p.suffix.lower() in AUDIO_TYPES)
    return [p for p in tracks if mood is None or _mood_of_file(p) == mood]


USED_MUSIC_JSON = config.ROOT / "data" / "used_music.json"


def next_track(mood: str = "bollywood"):
    """The track for this mood used longest ago (never-used first), so Reels rotate.
    No track for the mood: a 'general' track; none at all: None."""
    import json
    tracks = own_tracks(mood) or own_tracks("general")
    if not tracks:
        return None
    try:
        used = json.loads(USED_MUSIC_JSON.read_text())
    except (FileNotFoundError, ValueError):
        used = []
    order = {name: i for i, name in enumerate(used)}
    return min(tracks, key=lambda p: (order.get(p.name, -1), p.name))


def mark_track_used(track: Path):
    import json
    try:
        used = json.loads(USED_MUSIC_JSON.read_text())
    except (FileNotFoundError, ValueError):
        used = []
    used = [n for n in used if n != track.name] + [track.name]
    USED_MUSIC_JSON.write_text(json.dumps(used[-200:]))
    return USED_MUSIC_JSON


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


def make_story_image(post_jpg: Path, out_jpg: Path, label="NEW ON MELBOURNE MASALA") -> Path:
    frame = _tall_frame(post_jpg, label=label)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    frame.save(out_jpg, "JPEG", quality=92)
    return out_jpg


def _duration(audio: Path) -> float:
    """Length of an audio file in seconds (0 if unknown)."""
    import re
    r = subprocess.run([_ffmpeg(), "-i", str(audio)], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0


def make_reel(post_jpg: Path, music: Path, out_mp4: Path, seconds: int = 12,
              music_start: float = 0.0) -> Path:
    """Slow zoom over the tall frame, music faded in and out. H.264 + AAC, 30 fps."""
    length = _duration(music)
    if length and length < music_start + seconds:   # short track: start earlier
        music_start = max(0.0, length - seconds)
    loop = ["-stream_loop", "-1"] if length and length < seconds else []
    still = out_mp4.with_suffix(".frame.jpg")
    # Draw at 2x so the zoom moves smoothly.
    _tall_frame(post_jpg, reel=True).resize((SW * 2, SH * 2), Image.LANCZOS).save(still, "JPEG", quality=95)
    frames = seconds * 30
    vf = (f"zoompan=z='1+0.05*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
          f":d={frames}:s={SW}x{SH}:fps=30,format=yuv420p")
    af = f"afade=t=in:st=0:d=0.8,afade=t=out:st={seconds - 1.5}:d=1.5"
    cmd = [_ffmpeg(), "-y", "-loglevel", "error",
           "-loop", "1", "-i", str(still), *loop, "-ss", f"{music_start:.1f}", "-i", str(music),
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
