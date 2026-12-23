"""Post the next approved event(s) to Instagram.

    python -m mm.post --dry-run      # make the image + caption, post nothing
    python -m mm.post                # post for real (used by GitHub Actions)
"""
import argparse
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

from . import config
from .captions import add_follow, reel_lines, write_caption
from .events import archive_files, load_events, ready_to_post, save_events
from .instagram import publish_carousel, publish_photo, publish_reel, publish_story
from . import photos as photos_mod
from .photos import add_credit, background_for, mark_used
from .bold import render_event
from .poster import render, render_with_photo
from .video import (is_bollywood, make_reel, make_story_image, mark_track_used,
                    mood_for, music_for, next_track)


def _git(*args):
    subprocess.run(["git", *args], check=True, cwd=config.ROOT)


def _commit_and_push(paths, message):
    if not config.IN_GITHUB_ACTIONS:
        return
    _git("add", *[str(p) for p in paths])
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=config.ROOT).returncode == 0:
        return
    _git("commit", "-m", message)
    _git("pull", "--rebase", "--autostash", "--quiet")
    _git("push", "--quiet")


def _public_url(rel_path: str) -> str:
    if config.IMAGE_BASE_URL:
        return f"{config.IMAGE_BASE_URL}/{rel_path}"
    if config.IN_GITHUB_ACTIONS and config.GITHUB_REPOSITORY:
        return (f"https://raw.githubusercontent.com/{config.GITHUB_REPOSITORY}/"
                f"{config.GITHUB_REF_NAME}/{rel_path}")
    sys.exit("No public image URL: run this in GitHub Actions or set IMAGE_BASE_URL.")


def _wait_until_public(url, timeout_s=120):
    waited = 0
    while waited < timeout_s:
        try:
            r = requests.head(url, timeout=15, allow_redirects=True)
            if r.status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(5)
        waited += 5
    raise RuntimeError(f"File never became reachable at {url}. Is the repository public?")


def _video_urls(rel_path: str):
    """Places Instagram can download the video from: jsDelivr (serves it as
    video/mp4) first, then GitHub's raw link."""
    urls = []
    if config.IN_GITHUB_ACTIONS and config.GITHUB_REPOSITORY:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=config.ROOT,
                             capture_output=True, text=True).stdout.strip()
        if sha:
            urls.append(f"https://cdn.jsdelivr.net/gh/{config.GITHUB_REPOSITORY}@{sha}/{rel_path}")
    urls.append(_public_url(rel_path))
    return urls


def _wants_reel(e) -> bool:
    """Every post when POST_AS_REEL is on; otherwise only Bollywood / desi music events."""
    return config.POST_AS_REEL not in ("no", "false", "0", "image", "photo")


def _music_reel(e) -> bool:
    """Should this event be a Reel with your music? (REEL_CATEGORIES, or format = reel)"""
    fmt = e.format.strip().lower()
    if fmt == "reel":
        return True
    if fmt == "photo" or e.category == "deal":
        return False
    cats = config.REEL_CATEGORIES
    if "none" in cats:
        return False
    return ("all" in cats or (e.category or "other").lower() in cats
            or ("bollywood" in cats and is_bollywood(e)))


def _summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def _post_group(items, dry_run=False) -> bool:
    """Post several same-day items as one carousel: a cover, then one slide per item."""
    from .bundle import cover_event, date_text, group_of, headline, post_key, write_caption as group_caption
    from .festive import render_event as festive_event, render_group_cover
    kind = group_of(items[0])
    title, kicker = headline(kind, items)
    when = date_text(kind, items)
    key = post_key(kind, items)
    folder = f"docs/groups/{key}"
    total = len(items) + 1
    print(f"\n=== Group post: {title} ({len(items)} items) ===")
    ai_any, credits, rels = False, [], []

    def _picture(ev):
        """The AI picture (one retry). Stops the group rather than use an unrelated photo."""
        img, cr = background_for(ev)
        if config.PHOTO_SOURCE == "ai" and not (cr and cr.get("ai")):
            time.sleep(0 if dry_run else 20)
            img, cr = background_for(ev)
            if not (cr and cr.get("ai")):
                raise RuntimeError(photos_mod.LAST_PICTURE_NOTE or "no AI picture")
        return img, cr

    # Make every picture first and save them, so a retry never pays for the same one twice.
    cover = cover_event(kind, items, key)
    try:
        for ev in [cover, *items]:
            _picture(ev)
    except Exception as exc:
        print(f"Group post held: {exc}", file=sys.stderr)
        _summary(f"### Not posted: {title}\n\nA picture could not be made, so nothing was posted. "
                 f"It will try again at the next run.\n\n**Reason:** {exc}\n")
        from .ai_image import AI_DIR
        if config.IN_GITHUB_ACTIONS and AI_DIR.exists():
            _commit_and_push(sorted(AI_DIR.glob("*")), f"AI pictures for {key}")
        return False
    photo, credit = background_for(cover)
    notes = [f"Cover: {photos_mod.LAST_PICTURE_NOTE}"]
    if photo is None:
        from PIL import Image
        photo = Image.new("RGB", (1080, 1350), (240, 220, 200))
    rel = f"{folder}/00-cover.jpg"
    render_group_cover(title, kicker, when, config.ROOT / rel, photo, items, kind=kind,
                       credit=credit if config.SHOW_PHOTO_CREDIT else None, counter=f"1/{total}")
    rels.append(rel)
    credits.append(credit)
    for i, e in enumerate(items, start=2):
        photo, credit = background_for(e)
        notes.append(f"{e.title[:40]}: {photos_mod.LAST_PICTURE_NOTE}")
        if photo is None:
            from PIL import Image
            photo = Image.new("RGB", (1080, 1350), (240, 220, 200))
        rel = f"{folder}/{i - 1:02d}-{e.id[:40]}.jpg"
        why = [e.details] if e.details else []
        festive_event(e, config.ROOT / rel, photo, credit if config.SHOW_PHOTO_CREDIT else None,
                      why=why, counter=f"{i}/{total}")
        rels.append(rel)
        credits.append(credit)
    ai_any = any(c and c.get("ai") for c in credits)
    if ai_any:
        from .ai_image import AI_DIR, mark_ai
        for r in rels:
            mark_ai(config.ROOT / r)
    caption = add_follow(group_caption(kind, items))
    print(caption)
    _summary(f"### {'Preview' if dry_run else 'Posting'}: {title} (carousel of {total})\n\n"
             + "\n".join(f"- {e.title}" for e in items) + "\n\n**Pictures:**\n"
             + "\n".join(f"- {n}" for n in notes) + f"\n\n```\n{caption}\n```\n")
    if config.IN_GITHUB_ACTIONS and ai_any and AI_DIR.exists():
        try:
            _commit_and_push(sorted(AI_DIR.glob("*")), f"AI pictures for {key}")
        except Exception as exc:
            print(f"  could not save the AI pictures: {exc}", file=sys.stderr)
    if dry_run:
        return True
    try:
        files = [config.ROOT / r for r in rels]
        _commit_and_push(files, f"Add group post files for {key}")
        urls = [_public_url(r) for r in rels]
        for u in urls:
            _wait_until_public(u)
        result = publish_carousel(urls, caption)
    except Exception as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        _summary(f"**Group post failed:** {exc}\n")
        return False
    if config.IN_GITHUB_ACTIONS:
        _git("pull", "--rebase", "--autostash", "--quiet")
    latest = load_events()
    ids = {e.id for e in items}
    now = datetime.now(config.TZ).isoformat(timespec="minutes")
    for row in latest:
        if row.id in ids:
            row.posted, row.ig_media_id, row.posted_at = "yes", result["id"], now
    save_events(latest)
    changed = [config.EVENTS_CSV, *archive_files()]
    for c in credits:
        if c:
            mark_used(c["id"])
    changed.append(config.USED_PHOTOS_JSON)
    if config.PHOTO_CACHE_JSON.exists():
        changed.append(config.PHOTO_CACHE_JSON)
    _commit_and_push(changed, f"Posted group {key}")
    if config.POST_TO_STORY:   # after the post is recorded, so a Story problem can't cause a re-post
        try:
            from .stories import share_group
            n = share_group(key, [config.ROOT / r for r in rels])
            _summary(f"Story matches the post: all {n} slides shared.\n")
        except Exception as exc:
            print(f"  Story problem: {exc}", file=sys.stderr)
            _summary(f"Story problem (the post itself is fine): {exc}\n")
    print(f"Posted! {result.get('permalink', '')}")
    _summary(f"Posted: {result.get('permalink') or result['id']}\n")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="make images and captions only")
    ap.add_argument("--limit", type=int, default=config.POSTS_PER_RUN)
    args = ap.parse_args()

    # Finish any Story that stopped partway last time, so it matches its post.
    if not args.dry_run and config.POST_TO_STORY:
        try:
            from .stories import catch_up
            for note in catch_up():
                print(note)
                _summary(f"- {note}\n")
        except Exception as exc:
            print(f"  Story catch-up failed: {exc}", file=sys.stderr)
    # Safety alerts first: extreme heat / Total Fire Ban today (morning) or tomorrow (evening).
    try:
        from .alerts import check as safety_check
        alert = safety_check()
        if alert:
            _summary(f"### Safety alert: {alert.title}\n\n"
                     + ("Posting now.\n\n" if alert.approved == "now" else
                        "Waiting for your approval in events.csv.\n\n"))
    except Exception as exc:
        print(f"  safety alert check failed: {exc}", file=sys.stderr)
    events = load_events()
    ready = ready_to_post(events)
    # Events set to format = reel wait (without blocking others) until there is music.
    waiting = [e for e in ready if e.format.strip().lower() == "reel"
               and not e.image_url and next_track(mood_for(e)) is None]
    for e in waiting:
        print(f"Waiting for music in assets/music/: {e.title}")
        _summary(f"Waiting for music in assets/music/ (format = reel): {e.title}\n")
    ready = [e for e in ready if e not in waiting]
    # Same-day items of one kind (e.g. several Boxing Day sales) go out as ONE carousel.
    from .bundle import find_bundle
    group = find_bundle(ready)
    if group:
        ok = _post_group(group, args.dry_run)
        if not ok and not args.dry_run:
            sys.exit(1)
        ready = [e for e in ready if all(e.id != g.id for g in group)]
        args.limit -= 1
        if args.limit <= 0:
            return
    queue = ready[: args.limit]
    if not queue and group:
        return
    if not queue:
        print("Nothing to post: no approved, upcoming, unposted events.")
        _summary("Nothing to post today: no approved, upcoming, unposted events in data/events.csv.")
        return

    failures = 0
    for e in queue:
        print(f"\n=== {e.title} ({e.date or 'no date'}) ===")
        caption = e.caption.replace("\\n", "\n").strip() if e.caption else write_caption(e)
        credit = None
        reel_file = story_file = used_music_file = None
        music_label = ""

        if e.image_url:
            image_url, image_file = e.image_url, None
        else:
            rel = f"docs/posts/{e.id}.jpg"
            photo, credit = background_for(e)
            if photo is not None and config.POST_STYLE == "festive":
                from .festive import render_event as festive_event
                # Deals: use the careful wording from the row's details, never generated hype.
                why = ([e.details] if e.details else []) if e.category == "deal" else reel_lines(e)
                image_file = festive_event(e, config.ROOT / rel, photo,
                                           credit if config.SHOW_PHOTO_CREDIT else None, why=why)
            elif photo is not None and config.POST_STYLE != "classic":
                image_file = render_event(e, config.ROOT / rel, photo,
                                          credit if config.SHOW_PHOTO_CREDIT else None)
            elif photo is not None:
                image_file = render_with_photo(e, config.ROOT / rel, photo,
                                               credit if config.SHOW_PHOTO_CREDIT else None)
            else:
                image_file = render(e, config.ROOT / rel)
            image_url = None if args.dry_run else _public_url(rel)
            print(f"Image: {image_file}")

            if (not _wants_reel(e)) and _music_reel(e):
                mood = mood_for(e)
                track = next_track(mood)
                if track is None:
                    if e.format.strip().lower() == "reel":
                        print(f"  format = reel but no music in assets/music/ yet: waiting")
                        _summary(f"### Waiting: {e.title}\n\nSet to post as a Reel, but there is no "
                                 f"music in assets/music/ yet. It will post once you add tracks.\n")
                        continue
                    print(f"  no {mood} music in assets/music/ yet: photo post")
                else:
                    try:
                        out_mp4 = config.ROOT / f"docs/posts/{e.id}.mp4"
                        reel_file = make_reel(image_file, track, out_mp4, config.REEL_SECONDS,
                                              music_start=config.MUSIC_START)
                        music_label = track.stem
                        used_music_file = mark_track_used(track)
                        print(f"Reel: {reel_file} (music: {music_label})")
                    except Exception as exc:
                        reel_file = None
                        print(f"  could not make the Reel ({exc}); posting the photo instead",
                              file=sys.stderr)
            elif _wants_reel(e) and e.format.strip().lower() != "photo":
                try:
                    import tempfile
                    tmp = Path(tempfile.mkdtemp())
                    out_mp4 = config.ROOT / f"docs/posts/{e.id}.mp4"
                    if photo is not None:
                        # Animated Reel describing the event (photo, headline, why go, when/where/price)
                        from .reel import event_reel
                        labels = []

                        def _music(seconds):
                            path, label = music_for(e.category, e.id, int(seconds) + 1, tmp)
                            labels.append(label)
                            return path
                        reel_file = event_reel(e, photo, reel_lines(e), _music, out_mp4)
                        music_label = labels[0] if labels else "music"
                    else:
                        music, music_label = music_for(e.category, e.id, config.REEL_SECONDS, tmp)
                        reel_file = make_reel(image_file, music, out_mp4, config.REEL_SECONDS)
                    print(f"Reel: {reel_file} (music: {music_label})")
                except Exception as exc:
                    print(f"  could not make the Reel ({exc}); posting the photo instead",
                          file=sys.stderr)
            if config.POST_TO_STORY:
                story_file = make_story_image(image_file, config.ROOT / f"docs/posts/{e.id}-story.jpg")
        ai_used = bool(credit and credit.get("ai"))
        if ai_used:
            from .ai_image import ai_files, mark_ai
            for f in (image_file, story_file):
                if f:
                    mark_ai(Path(f))
            # Keep the AI picture (also after a preview), so the real post reuses it.
            if config.IN_GITHUB_ACTIONS and ai_files(e):
                try:
                    _commit_and_push(ai_files(e), f"AI picture for {e.id}")
                except Exception as exc:
                    print(f"  could not save the AI picture: {exc}", file=sys.stderr)
        caption = add_follow(add_credit(caption, credit if config.SHOW_PHOTO_CREDIT else None))
        print(caption)

        _summary(f"### {'Preview' if args.dry_run else 'Posting'}: {e.title}\n\n"
                 + (f"Reel with music ({music_label})\n\n" if reel_file else "Photo post\n\n")
                 + (f"**Picture:** {photos_mod.LAST_PICTURE_NOTE}\n\n" if photos_mod.LAST_PICTURE_NOTE else "")
                 + f"```\n{caption}\n```\n")
        if args.dry_run:
            continue

        try:
            files = [f for f in (image_file, reel_file, story_file, used_music_file) if f]
            if files:
                _commit_and_push(files, f"Add post files for {e.id}")
                _wait_until_public(image_url)
            result, video_url = None, None
            if reel_file:
                for url in _video_urls(f"docs/posts/{e.id}.mp4"):
                    try:
                        _wait_until_public(url, timeout_s=180)
                        result = publish_reel(url, caption, cover_url=image_url)
                        video_url = url
                        print(f"Posted as a Reel from {url.split('/')[2]}")
                        break
                    except Exception as exc:
                        print(f"  Reel from {url.split('/')[2]} failed: {exc}", file=sys.stderr)
                        _summary(f"Reel attempt failed ({url.split('/')[2]}): {exc}\n")
                if result is None:
                    print("  posting the photo instead", file=sys.stderr)
            if result is None:
                result = publish_photo(image_url, caption)
        except Exception as exc:
            failures += 1
            print(f"FAILED: {exc}", file=sys.stderr)
            _summary(f"**Failed:** {exc}\n")
            continue

        # The Story is a bonus: a failure here never stops the post.
        if config.POST_TO_STORY and (video_url or story_file):
            try:
                from .stories import share_files
                share_files(e.id, [(str((reel_file or story_file).relative_to(config.ROOT)), "video")
                                   if video_url else (f"docs/posts/{e.id}-story.jpg", "image")])
                print("Shared to Story.")
                _summary("Shared to Story.\n")
            except Exception as exc:
                print(f"  Story failed: {exc}", file=sys.stderr)
                _summary(f"Story failed (the post itself is fine): {exc}\n")

        # Re-read the list first so edits you made while this ran are kept.
        if config.IN_GITHUB_ACTIONS:
            _git("pull", "--rebase", "--autostash", "--quiet")
        latest = load_events()
        for row in latest:
            if row.id == e.id:
                row.posted = "yes"
                row.ig_media_id = result["id"]
                row.posted_at = datetime.now(config.TZ).isoformat(timespec="minutes")
        save_events(latest)
        changed = [config.EVENTS_CSV, *archive_files()]
        if credit:
            mark_used(credit["id"])  # don't reuse the same photo
            changed.append(config.USED_PHOTOS_JSON)
        if config.PHOTO_CACHE_JSON.exists():
            changed.append(config.PHOTO_CACHE_JSON)
        _commit_and_push(changed, f"Posted {e.id}")
        print(f"Posted! {result.get('permalink', '')}")
        _summary(f"Posted: {result.get('permalink') or result['id']}\n")

    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
