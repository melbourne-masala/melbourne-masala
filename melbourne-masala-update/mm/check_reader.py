"""Test the Instagram reader on each account in data/sources.csv.

    python -m mm.check_reader
"""
import sys

from .read_instagram import ReaderError, recent_posts
from .sources import load_sources


def main():
    accounts = [s["source"] for s in load_sources() if s["type"] == "instagram"]
    if not accounts:
        sys.exit("No Instagram accounts in data/sources.csv.")
    failed = 0
    for handle in accounts:
        try:
            posts = recent_posts(handle)
            print(f"OK   @{handle.lstrip('@')}: {len(posts)} recent posts readable")
        except ReaderError as exc:
            failed += 1
            print(f"FAIL {exc}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
