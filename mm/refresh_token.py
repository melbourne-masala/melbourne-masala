"""Get a fresh Instagram token and write it to a file for the workflow to
save back into GitHub Secrets. The token itself is never printed."""
import os
import sys

from .instagram import refresh_token


def main():
    out = os.environ.get("NEW_TOKEN_FILE", "new_token.txt")
    data = refresh_token()
    token = data["access_token"]
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::add-mask::{token}")
    with open(out, "w", encoding="utf-8") as f:
        f.write(token)
    days = int(data.get("expires_in", 0)) // 86400
    print(f"Token refreshed. Valid for about {days} days.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Token refresh failed: {exc}")
