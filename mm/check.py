"""Quick health check: is the Instagram token working?

    python -m mm.check
"""
import sys

from .instagram import whoami


def main():
    try:
        me = whoami()
    except Exception as exc:
        sys.exit(f"Instagram connection FAILED: {exc}")
    print(f"Connected to Instagram as @{me.get('username')} (user_id {me.get('user_id')}).")


if __name__ == "__main__":
    main()
