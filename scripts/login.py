"""One-time interactive login.

Opens a visible browser on the shared profile and waits until you reach the
TikTok One for Partners projects page. After that the profile holds the session
and every other script can run headless.

    uv run --with playwright python scripts/login.py
    uv run --with playwright python scripts/login.py --channel chrome
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from browser import PROFILE_DIR, PROJECTS_URL, launch  # noqa: E402

TIMEOUT_SECONDS = 600
POLL_SECONDS = 3


def main() -> None:
    channel = None
    for i, arg in enumerate(sys.argv):
        if arg == "--channel" and i + 1 < len(sys.argv):
            channel = sys.argv[i + 1]

    print(f"[login] profile : {PROFILE_DIR}")
    print("[login] opening a browser window — finish the TikTok for Business login there.")

    pw, ctx = launch(headless=False, channel=channel)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(PROJECTS_URL, wait_until="domcontentloaded", timeout=60_000)
    except Exception as exc:  # slow SPA, not fatal — the user can navigate manually
        print(f"[login] initial navigation was slow ({exc}); navigate manually if needed.")

    deadline = time.time() + TIMEOUT_SECONDS
    logged_in = False
    while time.time() < deadline:
        try:
            url = page.url
        except Exception:
            print("[login] window was closed before login completed.")
            return
        if "forpartners" in url and "/login" not in url:
            # Confirm the SPA actually rendered rather than bouncing back to login.
            try:
                page.wait_for_selector("text=Projects", timeout=15_000)
                logged_in = True
                break
            except Exception:
                pass
        time.sleep(POLL_SECONDS)

    if logged_in:
        print(f"[login] OK — session stored in {PROFILE_DIR}")
        print("[login] you can close the window now.")
    else:
        print("[login] timed out waiting for the projects page; re-run when ready.")

    try:
        ctx.close()
    except Exception:
        pass
    pw.stop()


if __name__ == "__main__":
    main()