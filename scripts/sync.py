"""Fill the "Video posted" total into the Feishu sheet.

Joins on column U ("Campaign ID"). Column F is a parent campaign id shared by
up to 46 rows, so it cannot address a row; matching on the project name in
column D is unsafe because 26 campaign names are shared by more than one
campaign in TTO. Column U resolves 135/136 rows in Q3 and 52/52 in Q4 (2026-12).

Dry run by default. Pass --apply to write.

    # what would change
    uv run --with playwright python scripts/sync.py --sheet Y26-Q3

    # one row smoke test
    uv run --with playwright python scripts/sync.py --sheet Y26-Q3 --only-id 7694136494848311348 --apply
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from browser import load_config  # noqa: E402
from feishu import Feishu, cell_text  # noqa: E402

ID_PREFIX = re.compile(r"^ID[:：]\s*")

# Project names contain characters the Windows GBK console cannot encode.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def read_sheet(cfg: dict, sheet_key: str, fs: Feishu) -> list[dict]:
    sheet_id = cfg["sheets"][sheet_key]
    token = cfg["spreadsheet_token"]
    start = cfg.get("header_rows", 1) + 1
    cid_col = cfg.get("campaign_id_column", "U")
    blank_col = cfg.get("blank_check_column", "V")
    last_col = max(cid_col, cfg.get("value_column", "I"), blank_col)
    rows = fs.read(token, f"{sheet_id}!A{start}:{last_col}600")

    name_idx = ord(cfg.get("name_column", "D")) - ord("A")
    fid_idx = ord(cfg.get("id_column", "F")) - ord("A")
    cid_idx = ord(cid_col) - ord("A")
    val_idx = ord(cfg.get("value_column", "I")) - ord("A")
    blank_idx = ord(blank_col) - ord("A")

    out = []
    for offset, row in enumerate(rows):
        get = lambda i: cell_text(row[i]) if i < len(row) else ""  # noqa: E731
        name = get(name_idx).strip()
        if not name:
            continue
        out.append(
            {
                "row": start + offset,
                "name": name,
                "fid": ID_PREFIX.sub("", get(fid_idx).strip()).strip(),
                "cid": re.sub(r"\D", "", get(cid_idx)),
                "current": get(val_idx).strip(),
                "blank": get(blank_idx).strip(),
            }
        )
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", required=True, choices=["Y26-Q3", "Y26-Q4"])
    ap.add_argument("--apply", action="store_true", help="write to Feishu (default: dry run)")
    ap.add_argument("--only-name", default=None, help="substring filter on column D")
    ap.add_argument("--only-id", default=None, help="exact campaign id from column U")
    ap.add_argument("--rows", default=None, help="inclusive row range, e.g. 2:101")
    ap.add_argument("--blank-col", default=None,
                    help="only rows whose value in this column is blank, e.g. V")
    ap.add_argument("--include-filled", action="store_true",
                    help="also recompute rows that already have a number")
    ap.add_argument("--channel", default="chrome")
    ap.add_argument("--ready-timeout", type=int, default=1800)
    args = ap.parse_args()

    cfg = load_config()
    fs = Feishu(cfg["feishu_app_id"], cfg["feishu_app_secret"])
    rows = read_sheet(cfg, args.sheet, fs)
    if args.only_name:
        needle = args.only_name.strip().lower()
        rows = [r for r in rows if needle in r["name"].strip().lower()]
    if args.only_id:
        rows = [r for r in rows if r["cid"] == args.only_id.strip()]
    if args.blank_col:
        rows = [r for r in rows if not r["blank"]]
        print(f"[sync] V blank filter: {len(rows)} rows", flush=True)
    if args.rows:
        lo, hi = (int(x) for x in args.rows.split(":"))
        rows = [r for r in rows if lo <= r["row"] <= hi]
        print(f"[sync] row range {lo}-{hi}: {len(rows)} rows", flush=True)
    if not rows:
        raise SystemExit("no sheet rows matched")

    ids = [r["cid"] for r in rows if r["cid"]]
    print(f"[sync] {args.sheet}: {len(rows)} rows, {len(set(ids))} ids from column U", flush=True)

    from tto import REGION_HOSTS, fetch_by_ids  # lazy: only the TTO path needs a browser

    res = fetch_by_ids(cfg, ids, channel=args.channel, ready_timeout=args.ready_timeout)
    counts, missing = res["counts"], set(res["missing"])

    updates = []
    unchanged = no_match = 0
    print(f"\n{'row':>5}  {'project':<38} {'us':>3} {'eu':>3} {'row':>4} {'total':>6}  was", flush=True)
    for r in rows:
        cid = r["cid"]
        if not cid or cid not in counts:
            no_match += 1
            why = "NO-U" if not cid else "NOMATCH"
            print(f"{r['row']:>5}  {r['name'][:38]:<38} {'—':>3} {'—':>3} {'—':>4} {why:>7}  {r['current']}", flush=True)
            continue
        per = counts[cid]
        values = {k: (per.get(k) if isinstance(per.get(k), int) else 0) for k in REGION_HOSTS}
        total = sum(values.values())
        same = str(total) == r["current"]
        if same:
            unchanged += 1
        flag = " =" if same else ""
        print(f"{r['row']:>5}  {r['name'][:38]:<38} {values['us']:>3} {values['eu']:>3} {values['row']:>4} "
              f"{total:>6}  {r['current']}{flag}", flush=True)
        if not same and (args.include_filled or not r["current"] or r["current"] == "0"):
            updates.append((r["row"], total))

    print(f"\n[sync] {len(updates)} rows to update, {unchanged} already correct, {no_match} unmatched", flush=True)
    if missing:
        print(f"[sync] ids not in TTO: {sorted(missing)[:10]}", flush=True)

    if not args.apply:
        print("[sync] dry run — nothing written. add --apply to commit.", flush=True)
        return
    if not updates:
        print("[sync] nothing to write.", flush=True)
        return

    sheet_id = cfg["sheets"][args.sheet]
    col = cfg["value_column"]
    payload = [(f"{sheet_id}!{col}{row}:{col}{row}", [[total]]) for row, total in updates]
    out = fs.write(cfg["spreadsheet_token"], payload)
    print(f"[sync] write result: code={out.get('code')} msg={out.get('msg')}", flush=True)
    if out.get("code"):
        raise SystemExit("write failed")


if __name__ == "__main__":
    main()