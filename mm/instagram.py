"""Instagram API with Instagram Login: publish a photo post and refresh the token.

Publishing is two steps: create a media container from a public JPEG URL,
wait until Instagram has processed it, then publish the container."""
import time

import requests

from . import config


class InstagramError(RuntimeError):
    pass


def _base():
    return f"https://graph.instagram.com/{config.GRAPH_VERSION}"


def _check(resp):
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400 or "error" in data:
        err = data.get("error", {})
        msg = err.get("error_user_msg") or err.get("message") or resp.text[:300]
        raise InstagramError(f"Instagram API error ({resp.status_code}): {msg}")
    return data


def _token():
    if not config.IG_ACCESS_TOKEN:
        raise InstagramError("IG_ACCESS_TOKEN is not set.")
    return config.IG_ACCESS_TOKEN


def get_user_id():
    if config.IG_USER_ID:
        return config.IG_USER_ID
    r = requests.get(f"{_base()}/me", params={"fields": "user_id,username",
                                              "access_token": _token()}, timeout=30)
    return str(_check(r)["user_id"])


def whoami():
    r = requests.get(f"{_base()}/me", params={"fields": "user_id,username",
                                              "access_token": _token()}, timeout=30)
    return _check(r)


def publish_photo(image_url: str, caption: str, max_wait_s: int = 300) -> dict:
    """Post one image. Returns {"id": media_id, "permalink": url}."""
    user_id = get_user_id()

    r = requests.post(f"{_base()}/{user_id}/media",
                      data={"image_url": image_url, "caption": caption,
                            "access_token": _token()}, timeout=60)
    container_id = _check(r)["id"]

    waited = 0
    while True:
        r = requests.get(f"{_base()}/{container_id}",
                         params={"fields": "status_code,status",
                                 "access_token": _token()}, timeout=30)
        status = _check(r)
        code = status.get("status_code")
        if code == "FINISHED":
            break
        if code in {"ERROR", "EXPIRED"}:
            raise InstagramError(f"Instagram could not process the image: {status.get('status', code)}")
        if waited >= max_wait_s:
            raise InstagramError("Timed out waiting for Instagram to process the image.")
        time.sleep(5)
        waited += 5

    r = requests.post(f"{_base()}/{user_id}/media_publish",
                      data={"creation_id": container_id, "access_token": _token()},
                      timeout=60)
    media_id = _check(r)["id"]

    permalink = ""
    try:  # cosmetic; the post is already live
        r = requests.get(f"{_base()}/{media_id}",
                         params={"fields": "permalink", "access_token": _token()},
                         timeout=30)
        permalink = _check(r).get("permalink", "")
    except Exception:
        pass
    return {"id": media_id, "permalink": permalink}


def refresh_token() -> dict:
    """Swap the current long-lived token for a fresh one (valid ~60 days).
    The token must be at least 24 hours old and not yet expired."""
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token",
                             "access_token": _token()}, timeout=30)
    return _check(r)  # {"access_token", "token_type", "expires_in"}
