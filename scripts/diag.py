"""Diagnose why the campaigns page produces no data.

Captures every XHR/fetch regardless of URL, screenshots the result, and reports
whether the session is still valid. Run this when probe.py comes back empty.

    uv run --with playwright python scripts/diag.py
    uv run --with playwright python scripts/diag.py --no-headless
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from browser import PROJECTS_URL, launch  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "probe_out"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=PROJECTS_URL)
    ap.add_argument("--headless", action="store_true", default=True)
    ap.add_argument("--no-headless", dest="headless", action="store_false")
    ap.add_argument("--channel", default=None)
    ap.add_argument("--wait", type=int, default=25)
    args = ap.parse_args()

    OUT.mkdir(exist_ok=True)
    pw, ctx = launch(headless=args.headless, channel=args.channel)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()

    reqs = []

    def on_response(resp):
        try:
            rt = resp.request.resource_type
            if rt not in ("xhr", "fetch", "document"):
                return
            reqs.append(
                {
                    "rt": rt,
                    "status": resp.status,
                    "method": resp.request.method,
                    "url": resp.url,
                    "len": len(resp.text() or ""),
                }
            )
        except Exception:
            reqs.append(
                {
                    "rt": "?", "status": -1, "method": "?",
                    "url": resp.url, "len": 0,
                }
            )

    page.on("response", on_response)

    print(f"[diag] goto {args.url}")
    try:
        page.goto(args.url, wait_until="load", timeout=90_000)
    except Exception as exc:
        print(f"[diag] goto: {exc}")

    print(f"[diag] waiting {args.wait}s for the SPA")
    time.sleep(args.wait)

    print(f"[diag] final url  : {page.url}")
    try:
        print(f"[diag] title      : {page.title()}")
    except Exception:
        pass

    # Does the DOM actually contain a campaign list?
    for sel in ("tbody tr", "[class*='campaign']", "[class*='project']", "text=In progress"):
        try:
            print(f"[diag] count {sel!r}: {page.locator(sel).count()}")
        except Exception as exc:
            print(f"[diag] count {sel!r}: error {exc}")

    body = ""
    try:
        body = page.inner_text("body")[:1500]
    except Exception:
        pass
    (OUT / "diag_body.txt").write_text(body, encoding="utf-8")
    print("[diag] body starts:", body[:200].replace("\n", " | "))

    shot = OUT / "diag.png"
    try:
        page.screenshot(path=str(shot), full_page=False)
        print(f"[diag] screenshot → {shot}")
    except Exception as exc:
        print(f"[diag] screenshot failed: {exc}")

    print(f"\n[diag] {len(reqs)} network responses:")
    for r in reqs:
        if "login" in r["url"] or r["status"] in (301, 302, 307, 401, 403):
            print(f"  ! {r['status']} {r['rt']:9} {r['url'][:130]}")
    for r in reqs:
        if r["rt"] in ("xhr", "fetch"):
            print(f"    {r['status']} {r['rt']:6} {r['len']:>7}B {r['url'][:130]}")

    # Persist the full list for inspection.
    (OUT / "diag_requests.json").write_text(
        json.dumps(reqs, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    ctx.close()
    pw.stop()


if __name__ == "__main__":
    main()