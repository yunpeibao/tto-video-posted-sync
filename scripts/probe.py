"""Discover the internal JSON endpoints behind the campaigns / project detail pages.

Records every XHR/fetch response, saves bodies to probe_out/, and greps them for
video-posted style fields.

TikTok blocks headless browsers with a 403 on the document itself, so this
script is headful by default.

    uv run --with playwright python scripts/probe.py --list
    uv run --with playwright python scripts/probe.py --list --click-first
    uv run --with playwright python scripts/probe.py --url "https://ads.tiktok.com/..."
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from browser import PROJECTS_URL, launch  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "probe_out"

VIDEO_KEY = re.compile(r"video|posted|post_num|postnum|publish", re.I)
STATIC = re.compile(r"\.(js|css|png|jpe?g|svg|woff2?|gif|webp|ico)(\?|$)", re.I)
NOISE_HOST = re.compile(r"(monitor|byteoversea|tiktokv|mcs|mssdk|cdn|static|survey)/", re.I)


def worth_saving(url: str) -> bool:
    if STATIC.search(url):
        return False
    if NOISE_HOST.search(url):
        return False
    return True


def walk(node, path="", depth=0):
    if depth > 8:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            p = f"{path}.{k}" if path else k
            if VIDEO_KEY.search(str(k)) and not isinstance(v, (dict, list)):
                yield p, v
            yield from walk(v, p, depth + 1)
    elif isinstance(node, list):
        for i, v in enumerate(node[:5]):
            yield from walk(v, f"{path}[{i}]", depth + 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=None)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--click-first", action="store_true")
    ap.add_argument("--paused", action="store_true")
    ap.add_argument("--headless", action="store_true", default=False)
    ap.add_argument("--no-headless", dest="headless", action="store_false")
    ap.add_argument("--channel", default="chrome")
    ap.add_argument("--wait", type=int, default=15)
    args = ap.parse_args()

    url = args.url or PROJECTS_URL
    OUT_DIR.mkdir(exist_ok=True)
    for old in OUT_DIR.glob("*.json"):
        if old.name.startswith("diag"):
            continue
        old.unlink()

    pw, ctx = launch(headless=args.headless, channel=args.channel)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    records: list[dict] = []
    phase = {"name": "list"}

    def on_response(resp):
        try:
            if resp.request.resource_type not in ("xhr", "fetch"):
                return
            if not worth_saving(resp.url):
                return
            body = resp.text()
            if not body or body.lstrip()[:1] not in "{[":
                return
            records.append(
                {
                    "phase": phase["name"],
                    "url": resp.url,
                    "status": resp.status,
                    "method": resp.request.method,
                    "post_data": resp.request.post_data,
                    "body": body,
                }
            )
        except Exception:
            pass

    page.on("response", on_response)

    print(f"[probe] goto {url}")
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=90_000)
    except Exception as exc:
        print(f"[probe] navigation: {exc}")
    if "login" in page.url:
        raise SystemExit("[probe] session expired — run scripts/login.py again")

    print(f"[probe] recording {args.wait}s of list traffic…")
    time.sleep(args.wait)

    if args.click_first:
        phase["name"] = "detail"
        print("[probe] opening the first project…")
        before = len(records)
        clicked = False
        for sel in (
            'a[href*="forpartners/"][href*="campaign"]',
            'a[href*="forpartners/"][href*="project"]',
            "tbody tr td a",
            "tbody tr",
        ):
            try:
                loc = page.locator(sel).first
                if loc.count():
                    print(f"[probe] clicking {sel}")
                    loc.click(timeout=10_000)
                    page.wait_for_load_state("domcontentloaded", timeout=60_000)
                    clicked = True
                    break
            except Exception as exc:
                print(f"[probe] {sel} failed: {str(exc)[:80]}")
        if clicked:
            print(f"[probe] now at {page.url}")
            time.sleep(args.wait)
            print(f"[probe] detail traffic: {len(records) - before} responses")
        else:
            print("[probe] could not open a project")

    if args.paused:
        print("[probe] window open — click through, then press Enter.")
        input()

    index = []
    for i, rec in enumerate(records):
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", rec["url"].split("?")[0])[-55:]
        path = OUT_DIR / f"{i:02d}_{rec['phase']}_{slug}.json"
        path.write_text(rec["body"], encoding="utf-8")
        hits = []
        try:
            hits = list(walk(json.loads(rec["body"])))[:8]
        except Exception:
            pass
        index.append(
            {
                "n": i,
                "phase": rec["phase"],
                "status": rec["status"],
                "len": len(rec["body"]),
                "url": rec["url"][:150],
                "hits": hits,
                "file": path.name,
            }
        )

    print(f"\n[probe] {len(index)} JSON responses → {OUT_DIR}\n")
    for row in sorted(index, key=lambda r: (r["phase"], -r["len"]))[:30]:
        print(f"  #{row['n']:02d} [{row['phase']}] {row['status']} {row['len']:>7}B  {row['url']}")
        for p, v in row["hits"]:
            print(f"        {p} = {v!r}")

    (OUT_DIR / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[probe] url at exit: {page.url}")
    ctx.close()
    pw.stop()


if __name__ == "__main__":
    main()