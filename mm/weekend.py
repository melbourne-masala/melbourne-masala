"""Weekly 'What's on in Melbourne this weekend' carousel: a cover slide plus one slide
per approved event happening Friday to Sunday, posted as an Instagram carousel. The
same slides go to the Story as a slideshow with soft music.

    python -m mm.weekend --dry-run     # make the slides, caption and Story video only
    python -m mm.weekend               # post for real (used by GitHub Actions)

Events count when `approved` is `yes` (also posted on their own) or `weekend`
(roundup only). Up to 9 events fit (Instagram allows 10 slides including the cover)."""
import argparse
import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from . import config
from .bold import render_cover, render_event
from .captions import write_weekend_caption
from .events import Event, load_events, today_melbourne
from .instagram import publish_carousel, publish_story
from .photos import background_for, mark_used
from .post import _commit_and_push, _public_url, _summary, _video_urls, _wait_until_public
from .poster import render
from .video import make_slideshow, make_story_image, music_for

MAX_EVENTS = 9
POSTED_JSON = config.ROOT / "data" / "weekends.json"


def weekend_window(today=None):
    """(Friday, Sunday) of this weekend if today is Fri-Sun, else the coming one."""
    today = today or today_melbourne()
    friday = today + timedelta(days=(4 - today.weekday()) % 7) if today.weekday() < 4 \
        else today - timedelta(days=today.weekday() - 4)
    return friday, friday + timedelta(days=2)


def date_text(fri, sun) -> str:
    if fri.month == sun.month:
        return f"{fri.day}–{sun.day} {sun.strftime('%B %Y')}"
    return f"{fri.day} {fri.strftime('%B')} – {sun.day} {sun.strftime('%B %Y')}"


def weekend_events(events, fri, sun, today=None):
    today = today or today_melbourne()
    start = max(today, fri)
    picked = [e for e in events
              if e.for_weekend and e.event_date
              and e.event_date <= sun and (e.last_date or e.event_date) >= start]
    # Events that finish on the day the roundup goes out are least useful: they go last.
    picked.sort(key=lambda e: ((e.last_date or e.event_date) <= today, e.event_date, e.title.lower()))
    chosen = picked[:MAX_EVENTS]
    chosen.sort(key=lambda e: (e.event_date, e.title.lower()))
    return chosen


def _load_posted():
    try:
        return json.loads(POSTED_JSON.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="make slides and caption only")
    ap.add_argument("--force", action="store_true", help="post even if this weekend was posted")
    args = ap.parse_args()

    fri, sun = weekend_window()
    key = fri.isoformat()
    if key in _load_posted() and not args.force and not args.dry_run:
        print(f"The roundup for the weekend of {key} was already posted.")
        _summary(f"The weekend roundup for {date_text(fri, sun)} was already posted.")
        return

    chosen = weekend_events(load_events(), fri, sun)
    label = date_text(fri, sun)
    if len(chosen) < 1:
        print(f"No approved events for {label}.")
        _summary(f"No approved events for the weekend of {label}. Approve some with "
                 "`yes` or `weekend` in data/events.csv.")
        return

    folder = config.ROOT / "docs" / "weekend" / key
    folder.mkdir(parents=True, exist_ok=True)
    credits = []

    cover_photo, cover_credit = background_for(Event(
        id=f"weekend-{key}", category="welcome", title="Melbourne skyline",
        venue="Melbourne CBD", photo="Melbourne skyline sunset"))
    slides = []
    if cover_photo is None:
        sys.exit("The weekend roundup needs background photos: add the PIXABAY_API_KEY secret.")
    slides.append(render_cover(label, folder / "00-cover.jpg", cover_photo,
                               cover_credit if config.SHOW_PHOTO_CREDIT else None,
                               count=len(chosen)))
    credits.append(cover_credit)
    if cover_credit:
        mark_used(cover_credit["id"])  # so no other slide picks the same photo

    for i, e in enumerate(chosen, 1):
        photo, credit = background_for(e)
        out = folder / f"{i:02d}-{e.id[:40]}.jpg"
        if photo is None:
            slides.append(render(e, out))
        else:
            slides.append(render_event(e, out, photo, credit if config.SHOW_PHOTO_CREDIT else None))
        credits.append(credit)
        if credit:
            mark_used(credit["id"])
        print(f"Slide {i}: {e.title}")

    caption = write_weekend_caption(chosen, label)
    story_video = None
    if config.POST_TO_STORY:
        tmp = Path(tempfile.mkdtemp())
        music, music_label = music_for("festival", f"weekend-{key}", int(2.8 * len(slides)) + 1, tmp)
        try:
            story_video = make_slideshow(slides, music, folder / "story.mp4")
            print(f"Story slideshow: {story_video} (music: {music_label})")
        except Exception as exc:
            print(f"  could not make the Story slideshow ({exc})", file=sys.stderr)

    print("\n" + caption)
    _summary(f"### {'Preview' if args.dry_run else 'Posting'}: weekend roundup {label}\n\n"
             f"{len(chosen)} events: " + ", ".join(e.title for e in chosen)
             + f"\n\n```\n{caption}\n```\n")
    if args.dry_run:
        return

    rel = [str(Path(s).relative_to(config.ROOT)) for s in slides]
    files = list(slides) + ([story_video] if story_video else [])
    _commit_and_push(files, f"Add weekend roundup slides for {key}")
    urls = [_public_url(r) for r in rel]
    for u in urls:
        _wait_until_public(u)

    if len(urls) >= 2:
        result = publish_carousel(urls, caption)
    else:  # only one slide: post the event slide alone
        from .instagram import publish_photo
        result = publish_photo(urls[-1], caption)
    print(f"Posted the carousel: {result.get('permalink', '')}")
    _summary(f"Posted: {result.get('permalink') or result['id']}\n")

    if config.POST_TO_STORY:
        try:
            done = False
            if story_video:
                for url in _video_urls(str(Path(story_video).relative_to(config.ROOT))):
                    try:
                        _wait_until_public(url, timeout_s=180)
                        publish_story(video_url=url)
                        done = True
                        break
                    except Exception as exc:
                        print(f"  Story video from {url.split('/')[2]} failed: {exc}", file=sys.stderr)
            if not done:  # fall back to the cover as an image Story
                story_img = make_story_image(Path(slides[0]), folder / "story-cover.jpg")
                _commit_and_push([story_img], f"Add weekend story image for {key}")
                story_url = _public_url(str(story_img.relative_to(config.ROOT)))
                _wait_until_public(story_url)
                publish_story(image_url=story_url)
            print("Shared to Story.")
            _summary("Shared to Story.\n")
        except Exception as exc:
            print(f"  Story failed: {exc}", file=sys.stderr)
            _summary(f"Story failed (the carousel itself is fine): {exc}\n")

    posted = _load_posted()
    posted[key] = {"media_id": result["id"], "events": [e.id for e in chosen],
                   "posted_at": datetime.now(config.TZ).isoformat(timespec="minutes")}
    POSTED_JSON.write_text(json.dumps(posted, indent=1))
    changed = [POSTED_JSON]
    if any(credits):
        changed.append(config.USED_PHOTOS_JSON)
    if config.PHOTO_CACHE_JSON.exists():
        changed.append(config.PHOTO_CACHE_JSON)
    _commit_and_push(changed, f"Posted weekend roundup {key}")


if __name__ == "__main__":
    main()
