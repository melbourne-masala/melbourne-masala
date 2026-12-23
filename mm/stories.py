"""Keeps the Story in sync with the post: every slide, same pictures, same order.

Every kind of post (single, group carousel, weekend carousel, Reel) goes through here.
Frames are first written down in data/stories.json as waiting, and crossed off one by one as
Instagram accepts them. Anything left over after an error is added automatically at the next
posting run, or straight away with the workflow "Add slides to Story"
(python -m mm.stories). Nothing is ever shared twice."""
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import config
from .events import load_all_events

STORIES_JSON = config.ROOT / "data" / "stories.json"


def _load():
    try:
        return json.loads(STORIES_JSON.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def _tap_version(slide: Path, key: str, slides, events):
    """The slide drawn again saying 'Tap' instead of 'Swipe' (in a Story, swiping leaves it).
    Returns None when it can't be redrawn for free; the original slide is used then."""
    from PIL import Image
    from . import festive
    from .ai_image import cached_file
    from .bundle import cover_event, date_text, group_of, headline
    number, _, eid = slide.stem.partition("-")
    n = int(number) + 1
    by_id = {e.id[:40]: e for e in events}
    total, folder = len(slides), slide.parent
    items = [by_id[p.stem.partition("-")[2]] for p in slides[1:]
             if p.stem.partition("-")[2] in by_id]
    if len(items) != total - 1:
        return None
    kind = group_of(items[0])
    e = cover_event(kind, items, key) if n == 1 else by_id[eid]
    pic = cached_file(e)
    if not pic.exists():
        return None
    photo = Image.open(pic).convert("RGB")
    photo.info["ai"] = True
    out = folder / "story" / f"{number}-tap.jpg"
    festive.CUE = "Tap"
    try:
        if n == 1:
            title, kicker = headline(kind, items)
            festive.render_group_cover(title, kicker, date_text(kind, items), out, photo, items,
                                       kind=kind, counter=f"1/{total}")
        else:
            festive.render_event(e, out, photo, counter=f"{n}/{total}")
    finally:
        festive.CUE = "Swipe"
    return out


def _save(data, message):
    from .post import _commit_and_push
    STORIES_JSON.write_text(json.dumps(data, indent=1))
    _commit_and_push([STORIES_JSON], message)


def _publish(rel, kind):
    from .instagram import publish_story
    from .post import _public_url, _wait_until_public
    url = _public_url(rel)
    _wait_until_public(url)
    publish_story(**{"video_url" if kind == "video" else "image_url": url})


def _drain(key) -> int:
    """Share the waiting frames of one post in order. Raises if some are still left."""
    data = _load()
    entry = data["_waiting"][key]
    total, problem = entry["total"], None
    while entry["frames"]:
        rel, kind = entry["frames"][0]
        try:
            try:
                _publish(rel, kind)
            except Exception as exc:
                print(f"  Story frame failed once ({exc}); trying again", file=sys.stderr)
                time.sleep(config.STORY_RETRY)
                _publish(rel, kind)
        except Exception as exc:          # stop here so the slides stay in order
            problem = str(exc)
            break
        entry["frames"].pop(0)
        time.sleep(config.STORY_PAUSE)
    left = len(entry["frames"])
    if not left:
        data["_waiting"].pop(key)
        data[key] = total
    _save(data, f"Story for {key}: {total - left} of {total} shared")
    if problem:
        raise RuntimeError(f"{total - left} of {total} shared so far ({problem}). The rest will be "
                           "added at the next posting run, or run 'Add slides to Story' now.")
    return total


def share_files(key: str, frames) -> int:
    """frames: [(repo path, 'image' or 'video'), ...], already pushed. Returns how many are shared."""
    data = _load()
    data.setdefault("_waiting", {})[key] = {
        "at": datetime.now(config.TZ).isoformat(timespec="minutes"),
        "total": len(frames), "frames": [list(f) for f in frames]}
    _save(data, f"Story waiting for {key}")
    return _drain(key)


def share(key: str, slides, ai=True) -> int:
    """Turn every carousel slide into a Story frame and share them all, in order."""
    from .ai_image import mark_ai
    from .post import _commit_and_push
    from .video import make_story_image
    frames = []
    for i, s in enumerate(map(Path, slides)):
        base = s.parent if s.parent.name == "story" else s.parent / "story"
        frame = make_story_image(s, base / f"frame-{i:02d}.jpg",
                                 label="SEE OUR LATEST POST" if i == len(slides) - 1 else "TAP FOR MORE")
        if ai:
            mark_ai(frame)
        frames.append(frame)
    _commit_and_push(frames, f"Add Story frames for {key}")
    return share_files(key, [(str(f.relative_to(config.ROOT)), "image") for f in frames])


def share_group(key: str, slides) -> int:
    """The Story for a group carousel, from exactly the slides that were posted."""
    slides = [Path(s) for s in slides]
    events = load_all_events()
    out = []
    for s in slides:
        try:
            out.append(_tap_version(s, key, slides, events) or s)
        except Exception as exc:
            print(f"  using the original slide {s.name}: {exc}", file=sys.stderr)
            out.append(s)
    return share(key, out)


def catch_up() -> list:
    """Finish any Story that stopped partway in the last 20 hours. Returns lines for the summary."""
    notes = []
    for key, entry in list(_load().get("_waiting", {}).items()):
        age = datetime.now(config.TZ) - datetime.fromisoformat(entry["at"])
        if age > timedelta(hours=20):       # the first frames are about to expire: too late
            data = _load()
            data["_waiting"].pop(key, None)
            _save(data, f"Story for {key} is too old to finish")
            notes.append(f"Story for {key} could not be completed in time.")
            continue
        try:
            notes.append(f"Story for {key} is now complete: all {_drain(key)} shared.")
        except Exception as exc:
            notes.append(f"Story for {key}: {exc}")
    return notes


def main():
    from .post import _summary
    notes = catch_up() or ["Every Story already matches its post. Nothing to add."]
    print("\n".join(notes))
    _summary("### Story\n\n" + "\n".join(f"- {n}" for n in notes) + "\n")


if __name__ == "__main__":
    main()
