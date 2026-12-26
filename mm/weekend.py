"""Weekly 'What's on in Melbourne this weekend' roundup:

- a carousel: cover slide + one slide per approved event happening Friday to Sunday,
- a walkthrough Reel: an animated tour of the same events with soft music,
- a Story: the walkthrough Reel (or a slideshow / the cover if the Reel can't be made).

    python -m mm.weekend --dry-run      # make everything, post nothing
    python -m mm.weekend                # post carousel + Reel + Story
    python -m mm.weekend --reel-only    # post just the walkthrough Reel (+ Story)
    python -m mm.weekend --story-only   # redo just the Story

Events count when `approved` is `yes` (also posted on their own) or `weekend`
(roundup only). Up to 9 events fit (Instagram allows 10 carousel slides)."""
import argparse
import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image

from . import config
from .bold import render_cover, render_event
from .captions import add_follow, write_weekend_caption
from .events import POSTED_CSV, Event, load_all_events, load_events, today_melbourne
from .instagram import publish_carousel, publish_photo, publish_reel, publish_story
from .photos import background_for, mark_used
from .post import _commit_and_push, _public_url, _summary, _video_urls, _wait_until_public
from .poster import render
from .video import make_slideshow, make_story_image, music_for

# Instagram allows 10 slides: cover + picks list + 8 events (festive), or cover + 9 events.
MAX_EVENTS = 8 if config.POST_STYLE == "festive" else 9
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
              if e.for_weekend and e.event_date and e.category not in ("deal", "info")
              and e.event_date <= sun and (e.last_date or e.event_date) >= start]
    # Long-running things (exhibitions, seasons) already posted in an earlier week would fill the
    # slides again with the same pictures: keep the space for new events.
    done = {e.id for e in load_events(POSTED_CSV)}
    picked = [e for e in picked if e.event_date >= fri or not (e.is_posted or e.id in done)]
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


def _save_posted(key, **fields):
    posted = _load_posted()
    posted.setdefault(key, {}).update(fields)
    POSTED_JSON.write_text(json.dumps(posted, indent=1))


def _cover_event(key):
    return Event(id=f"weekend-{key}", category="welcome",
                 title="This weekend in Melbourne: what's on",
                 venue="Melbourne CBD", date=key if key[:4].isdigit() else "",
                 photo="Melbourne skyline sunset",
                 details="Weekend guide cover: a lively, colourful Melbourne city scene.")


def _photos(chosen, key, folder, reuse=True):
    """[(event, photo, credit)] for the cover and each event. Saved photos are reused,
    so the carousel, Reel and Story all show the same pictures."""
    pdir = folder / "photos"
    pdir.mkdir(parents=True, exist_ok=True)
    out = []
    for i, e in enumerate([_cover_event(key)] + chosen):
        saved = pdir / f"{i:02d}.jpg"
        meta = pdir / f"{i:02d}.json"
        if reuse and saved.exists():
            credit = json.loads(meta.read_text()) if meta.exists() else None
            img = Image.open(saved).convert("RGB")
            if credit and credit.get("ai"):
                img.info["ai"] = True
            out.append((e, img, credit))
            continue
        photo, credit = background_for(e)
        if credit:
            mark_used(credit["id"])  # so no other slide picks the same photo
        if photo is not None:
            photo.convert("RGB").save(saved, "JPEG", quality=90)
            meta.write_text(json.dumps(credit or {}))
        out.append((e, photo, credit))
    return out


def _make_reel(label, pics, folder, key):
    """The animated walkthrough Reel, or None if it can't be made."""
    try:
        from .reel import weekend_reel
        tmp = Path(tempfile.mkdtemp())
        labels = []

        def _music(seconds):
            path, lab = music_for("festival", f"weekend-{key}-reel", int(seconds) + 1, tmp)
            labels.append(lab)
            return path
        cover = pics[0][1]
        pairs = [(e, p) for e, p, _ in pics[1:] if p is not None]
        if cover is None or not pairs:
            return None
        out = weekend_reel(label, cover, pairs, _music, folder / "reel.mp4")
        print(f"Walkthrough Reel: {out} (music: {labels[0] if labels else '?'})")
        return out
    except Exception as exc:
        print(f"  could not make the walkthrough Reel ({exc})", file=sys.stderr)
        return None


def _post_video(video, publish, what):
    """Try each place Instagram can fetch the video from. Returns (result, url) or (None, None)."""
    for url in _video_urls(str(Path(video).relative_to(config.ROOT))):
        try:
            _wait_until_public(url, timeout_s=180)
            return publish(url), url
        except Exception as exc:
            print(f"  {what} from {url.split('/')[2]} failed: {exc}", file=sys.stderr)
            _summary(f"{what} attempt failed ({url.split('/')[2]}): {exc}\n")
    return None, None


def _post_story(video, slides, folder, key):
    if video:
        res, _ = _post_video(video, lambda u: publish_story(video_url=u), "Story video")
        if res:
            return
    story_img = make_story_image(Path(slides[0]), folder / "story-cover.jpg")
    _commit_and_push([story_img], f"Add weekend story image for {key}")
    story_url = _public_url(str(story_img.relative_to(config.ROOT)))
    _wait_until_public(story_url)
    publish_story(image_url=story_url)


def _slides_for(pics, label, folder):
    slides = []
    cover_e, cover_photo, cover_credit = pics[0]
    if cover_photo is None:
        sys.exit("The weekend roundup needs background photos: add the PIXABAY_API_KEY secret.")
    show = (lambda c: c if config.SHOW_PHOTO_CREDIT else None)
    events = [e for e, _, _ in pics[1:]]

    if config.POST_STYLE == "festive":
        from . import festive
        from .captions import reel_lines
        total = 2 + len(events)
        slides.append(festive.render_cover(label, folder / "00-cover.jpg", cover_photo, events,
                                           show(cover_credit), counter=f"1/{total}"))
        slides.append(festive.render_list(folder / "01-picks.jpg", cover_photo, events,
                                          counter=f"2/{total}"))
        for i, (e, photo, credit) in enumerate(pics[1:], 1):
            out = folder / f"{i + 1:02d}-{e.id[:40]}.jpg"
            if photo is None:
                slides.append(render(e, out))
            else:
                slides.append(festive.render_event(e, out, photo, show(credit), why=reel_lines(e),
                                                   counter=f"{i + 2}/{total}"))
            print(f"Slide {i + 2}: {e.title}")
        return slides

    slides.append(render_cover(label, folder / "00-cover.jpg", cover_photo, show(cover_credit),
                               count=len(events)))
    for i, (e, photo, credit) in enumerate(pics[1:], 1):
        out = folder / f"{i:02d}-{e.id[:40]}.jpg"
        if photo is None:
            slides.append(render(e, out))
        else:
            slides.append(render_event(e, out, photo, show(credit)))
        print(f"Slide {i}: {e.title}")
    return slides


def _photo_files(folder):
    return sorted((folder / "photos").glob("*")) if (folder / "photos").exists() else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="make everything, post nothing")
    ap.add_argument("--force", action="store_true", help="post even if this weekend was posted")
    ap.add_argument("--reel-only", action="store_true", help="post just the walkthrough Reel (+ Story)")
    ap.add_argument("--story-only", action="store_true", help="redo just the Story")
    args = ap.parse_args()

    fri, sun = weekend_window()
    key = fri.isoformat()
    label = date_text(fri, sun)
    folder = config.ROOT / "docs" / "weekend" / key
    folder.mkdir(parents=True, exist_ok=True)
    posted = _load_posted().get(key, {})

    chosen = weekend_events(load_all_events(), fri, sun)
    if args.reel_only or args.story_only:
        ids = posted.get("events")
        if ids:  # use exactly the events that were in the carousel
            by_id = {e.id: e for e in load_all_events()}
            chosen = [by_id[i] for i in ids if i in by_id] or chosen
    if not chosen:
        print(f"No approved events for {label}.")
        _summary(f"No approved events for the weekend of {label}. Approve some with "
                 "`yes` or `weekend` in data/events.csv.")
        return

    if not (args.reel_only or args.story_only) and posted.get("media_id") \
            and not args.force and not args.dry_run:
        print(f"The roundup for the weekend of {key} was already posted.")
        _summary(f"The weekend roundup for {label} was already posted "
                 "(tick 'Post again' or 'Reel only' to post more).")
        return

    # Photos: reuse saved ones unless we're redoing the whole roundup.
    pics = _photos(chosen, key, folder, reuse=not args.force)
    caption = add_follow(write_weekend_caption(chosen, label))
    reel_video = _make_reel(label, pics, folder, key) if (config.WEEKEND_REEL or args.reel_only) else None

    slides = []
    if not (args.reel_only or args.story_only):
        slides = _slides_for(pics, label, folder)
    else:
        slides = sorted(p for p in folder.glob("[0-9][0-9]-*.jpg")) or _slides_for(pics, label, folder)

    if any(c and c.get("ai") for _, _, c in pics):
        from .ai_image import AI_DIR, mark_ai
        for sl in slides:
            mark_ai(Path(sl))
        if config.IN_GITHUB_ACTIONS and AI_DIR.exists():
            try:
                _commit_and_push(sorted(AI_DIR.glob("*")), f"AI pictures for weekend {key}")
            except Exception as exc:
                print(f"  could not save the AI pictures: {exc}", file=sys.stderr)

    story_video = reel_video
    if story_video is None and config.POST_TO_STORY and config.WEEKEND_REEL:
        tmp = Path(tempfile.mkdtemp())
        music, _ = music_for("festival", f"weekend-{key}", int(2.8 * len(slides)) + 1, tmp)
        try:
            story_video = make_slideshow(slides, music, folder / "story.mp4")
        except Exception as exc:
            print(f"  could not make the Story slideshow ({exc})", file=sys.stderr)

    what = ("Reel only" if args.reel_only else "Story only" if args.story_only
            else "carousel + Reel + Story" if reel_video else "carousel + photo Story")
    print("\n" + caption)
    _summary(f"### {'Preview' if args.dry_run else 'Posting'} ({what}): weekend roundup {label}\n\n"
             f"{len(chosen)} events: " + ", ".join(e.title for e in chosen)
             + ("\n\nWalkthrough Reel made." if reel_video else "\n\nNo walkthrough Reel.")
             + f"\n\n```\n{caption}\n```\n")
    if args.dry_run:
        return

    files = [p for p in [*slides, reel_video, story_video] if p] + _photo_files(folder)
    _commit_and_push(list(dict.fromkeys(files)), f"Add weekend roundup files for {key}")
    slide_urls = [_public_url(str(Path(s).relative_to(config.ROOT))) for s in slides]
    for u in slide_urls:
        _wait_until_public(u)

    if not (args.reel_only or args.story_only):
        result = publish_carousel(slide_urls, caption) if len(slide_urls) >= 2 \
            else publish_photo(slide_urls[-1], caption)
        print(f"Posted the carousel: {result.get('permalink', '')}")
        _summary(f"Carousel posted: {result.get('permalink') or result['id']}\n")
        _save_posted(key, media_id=result["id"], events=[e.id for e in chosen],
                     posted_at=datetime.now(config.TZ).isoformat(timespec="minutes"))

    if reel_video and not args.story_only:
        res, _ = _post_video(reel_video, lambda u: publish_reel(u, caption, cover_url=slide_urls[0]),
                             "Reel")
        if res:
            print(f"Posted the walkthrough Reel: {res.get('permalink', '')}")
            _summary(f"Walkthrough Reel posted: {res.get('permalink') or res['id']}\n")
            _save_posted(key, reel_media_id=res["id"], events=[e.id for e in chosen])

    if config.POST_TO_STORY:
        try:
            if story_video is not None:
                _post_story(story_video, slides, folder, key)
            else:   # every slide, drawn with "Tap" instead of "Swipe"
                from . import festive, stories
                festive.CUE = "Tap"
                try:
                    story_slides = _slides_for(pics, label, folder / "story")
                finally:
                    festive.CUE = "Swipe"
                is_ai = any(c and c.get("ai") for _, _, c in pics)
                stories.share(f"weekend-{key}", story_slides, ai=is_ai)
            print("Shared to Story.")
            _summary("Shared to Story.\n")
        except Exception as exc:
            print(f"  Story failed: {exc}", file=sys.stderr)
            _summary(f"Story failed (the posts themselves are fine): {exc}\n")

    changed = [POSTED_JSON]
    if config.USED_PHOTOS_JSON.exists():
        changed.append(config.USED_PHOTOS_JSON)
    if config.PHOTO_CACHE_JSON.exists():
        changed.append(config.PHOTO_CACHE_JSON)
    _commit_and_push(changed, f"Posted weekend roundup ({what}) {key}")


if __name__ == "__main__":
    main()
