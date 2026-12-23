"""Share every slide of a carousel to the Story, in order, one Story frame per slide.

Used by the group posts (mm.post) and the weekend carousel (mm.weekend).
Run by hand (workflow "Add slides to Story") it adds the slides of the latest group post
that are not in the Story yet:  python -m mm.stories

data/stories.json remembers what was shared, so a second run never repeats a slide."""
import json
import sys
import time
from pathlib import Path

from . import config
from .events import load_all_events

STORIES_JSON = config.ROOT / "data" / "stories.json"


def _load():
    try:
        return json.loads(STORIES_JSON.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def _tap_version(slide: Path, folder: Path, events, total: int):
    """The slide drawn again saying 'Tap' instead of 'Swipe' (in a Story, swiping leaves it).
    Returns None when it can't be redrawn for free; the original slide is used then."""
    from PIL import Image
    from . import festive
    from .ai_image import AI_DIR, cached_file, mark_ai
    from .bundle import cover_event, date_text, group_of, headline
    number, _, eid = slide.stem.partition("-")
    n = int(number) + 1
    by_id = {e.id[:40]: e for e in events}
    items = [by_id[p.stem.partition("-")[2]] for p in slide_files(folder)[1:]
             if p.stem.partition("-")[2] in by_id]
    if len(items) != total - 1:
        return None
    kind = group_of(items[0])
    e = cover_event(kind, items) if n == 1 else by_id[eid]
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


def slide_files(folder: Path):
    return sorted(folder.glob("[0-9][0-9]-*.jpg"))


def share(key: str, slides, ai=True) -> int:
    """Post each slide as a Story frame, skipping ones already shared. Returns how many went up."""
    from .ai_image import mark_ai
    from .instagram import publish_story
    from .post import _commit_and_push, _public_url, _wait_until_public
    from .video import make_story_image
    done = _load()
    shared = done.setdefault(key, [])
    todo = [(i, Path(s)) for i, s in enumerate(slides) if i not in shared]
    if not todo:
        print("Every slide is already in the Story.")
        return 0
    frames = []
    for i, s in todo:
        base = s.parent if s.parent.name == "story" else s.parent / "story"
        frame = make_story_image(s, base / f"frame-{i:02d}.jpg", 
                                 label="SEE OUR LATEST POST" if i == len(slides) - 1 else "TAP FOR MORE")
        if ai:
            mark_ai(frame)
        frames.append((i, frame))
    _commit_and_push([f for _, f in frames], f"Add Story frames for {key}")
    count, problem = 0, None
    for i, frame in frames:
        url = _public_url(str(frame.relative_to(config.ROOT)))
        try:
            _wait_until_public(url)
            publish_story(image_url=url)
        except Exception as exc:   # stop here so the slides stay in order
            problem = f"stopped at slide {i + 1}: {exc}"
            break
        shared.append(i)
        count += 1
        time.sleep(config.STORY_PAUSE)
    STORIES_JSON.write_text(json.dumps(done, indent=1))
    _commit_and_push([STORIES_JSON], f"Shared {count} Story slides for {key}")
    if problem:
        raise RuntimeError(f"{count} of {len(frames)} slides shared, {problem}. "
                           "Run 'Add slides to Story' to add the rest.")
    return count


def share_group(key: str) -> int:
    folder = config.ROOT / "docs" / "groups" / key
    slides = slide_files(folder)
    events = load_all_events()
    out = []
    for s in slides:
        try:
            out.append(_tap_version(s, folder, events, len(slides)) or s)
        except Exception as exc:
            print(f"  using the original slide {s.name}: {exc}", file=sys.stderr)
            out.append(s)
    # Posts made before this feature already have their cover in the Story.
    if (folder / "story.jpg").exists():
        done = _load()
        if key not in done:
            done[key] = [0]
            STORIES_JSON.write_text(json.dumps(done, indent=1))
    return share(key, out)


def latest_group():
    """Key (folder name) of the group post published most recently."""
    from .bundle import group_of
    best = None
    for e in load_all_events():
        kind = group_of(e)
        if kind and e.is_posted and (config.ROOT / "docs" / "groups" / f"{kind}-{e.date}").is_dir():
            best = max(best or ("", ""), (e.posted_at, f"{kind}-{e.date}"))
    return best[1] if best else None


def main():
    from .post import _summary
    key = latest_group()
    if not key:
        _summary("No group post found.\n")
        return
    try:
        n = share_group(key)
        _summary(f"### Story\n\n{n} slides of {key} added to your Story.\n" if n
                 else "Every slide of the latest group post is already in the Story.\n")
    except Exception as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        _summary(f"**Story problem:** {exc}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
