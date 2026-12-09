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

import requests

from . import config
from .captions import write_caption
from .events import load_events, ready_to_post, save_events
from .instagram import publish_photo
from .photos import add_credit, background_for, mark_used
from .poster import render, render_with_photo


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
    raise RuntimeError(f"Image never became reachable at {url}. Is the repository public?")


def _summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="make images and captions only")
    ap.add_argument("--limit", type=int, default=config.POSTS_PER_RUN)
    args = ap.parse_args()

    events = load_events()
    queue = ready_to_post(events)[: args.limit]
    if not queue:
        print("Nothing to post: no approved, upcoming, unposted events.")
        _summary("Nothing to post today: no approved, upcoming, unposted events in data/events.csv.")
        return

    failures = 0
    for e in queue:
        print(f"\n=== {e.title} ({e.date or 'no date'}) ===")
        caption = write_caption(e)
        credit = None

        if e.image_url:
            image_url, image_file = e.image_url, None
        else:
            rel = f"docs/posts/{e.id}.jpg"
            photo, credit = background_for(e)
            if photo is not None:
                image_file = render_with_photo(e, config.ROOT / rel, photo,
                                               credit if config.SHOW_PHOTO_CREDIT else None)
            else:
                image_file = render(e, config.ROOT / rel)
            image_url = None if args.dry_run else _public_url(rel)
            print(f"Image: {image_file}")
        caption = add_credit(caption, credit if config.SHOW_PHOTO_CREDIT else None)
        print(caption)

        _summary(f"### {'Preview' if args.dry_run else 'Posting'}: {e.title}\n\n"
                 f"```\n{caption}\n```\n")
        if args.dry_run:
            continue

        try:
            if image_file:
                _commit_and_push([image_file], f"Add post image for {e.id}")
                _wait_until_public(image_url)
            result = publish_photo(image_url, caption)
        except Exception as exc:
            failures += 1
            print(f"FAILED: {exc}", file=sys.stderr)
            _summary(f"**Failed:** {exc}\n")
            continue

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
        changed = [config.EVENTS_CSV]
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
