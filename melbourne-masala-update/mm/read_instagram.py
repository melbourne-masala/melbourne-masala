"""Read recent public posts from other Instagram Business/Creator accounts
(Meta's Business Discovery, via the 'Melbourne Masala Reader' app)."""
import sys

import requests

from . import config

FIELDS = ("business_discovery.username({u}){{username,media.limit({n})"
          "{{id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,"
          "children{{media_type,media_url}}}}}}")


class ReaderError(RuntimeError):
    pass


def recent_posts(handle: str):
    """Newest posts first: [{id, caption, permalink, timestamp, image_url}]."""
    if not (config.FB_READ_TOKEN and config.IG_BUSINESS_ID):
        raise ReaderError("FB_READ_TOKEN or IG_BUSINESS_ID is not set.")
    username = handle.strip().lstrip("@")
    r = requests.get(
        f"https://graph.facebook.com/{config.GRAPH_VERSION}/{config.IG_BUSINESS_ID}",
        params={"fields": FIELDS.format(u=username, n=config.IG_POSTS_PER_ACCOUNT),
                "access_token": config.FB_READ_TOKEN}, timeout=30)
    data = r.json() if r.content else {}
    if r.status_code >= 400 or "error" in data:
        err = data.get("error", {})
        msg = err.get("error_user_msg") or err.get("message") or r.text[:200]
        if err.get("code") == 190:
            msg += " (FB_READ_TOKEN has expired: make a new one and update the secret)"
        raise ReaderError(f"@{username}: {msg}")

    posts = []
    for m in data.get("business_discovery", {}).get("media", {}).get("data", []):
        image = None
        if m.get("media_type") == "IMAGE":
            image = m.get("media_url")
        elif m.get("media_type") == "CAROUSEL_ALBUM":
            kids = m.get("children", {}).get("data", [])
            image = next((k.get("media_url") for k in kids if k.get("media_type") == "IMAGE"), None)
        else:  # VIDEO / REELS: the cover frame, if Instagram gives one
            image = m.get("thumbnail_url")
        posts.append({"id": m["id"], "caption": m.get("caption", ""),
                      "permalink": m.get("permalink", ""),
                      "timestamp": m.get("timestamp", ""), "image_url": image})
    return posts


def download_image(url: str):
    try:
        r = requests.get(url, timeout=30)
        ctype = r.headers.get("content-type", "image/jpeg").split(";")[0]
        if r.status_code == 200 and ctype in {"image/jpeg", "image/png", "image/webp", "image/gif"} \
                and len(r.content) < 4_500_000:
            return r.content, ctype
    except requests.RequestException as exc:
        print(f"  could not download image: {exc}", file=sys.stderr)
    return None, None
