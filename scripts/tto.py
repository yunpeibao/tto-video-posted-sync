"""TikTok One for Partners data access.

Confirmed by probing the live app (2026-12):

  campaign list   GET  {host}/CreativeOne/OrderQuery/PartnerCampaignList
  video counts    GET  {host}/CreativeOne/OrderQuery/PartnerGetCampaignOverview?campaignID=<id>
                       -> subPageCnt.videosListTotalCount  == the "Video posted" number
                       -> empty subPageCnt means the campaign is not enrolled in that region

Region is carried by the API host, not by a request parameter:

  us  -> ads.us.tiktok.com            (page param region=us_ttp)
  eu  -> ads-useast2a.tiktok.com      (page param region=eu_ttp)
  row -> ads.tiktok.com               (page param region=row)

TikTok 403s headless browsers on the document itself, so the browser is headed.
Verification challenges are normal: the script waits them out while the user
clears them in the window it opened.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from browser import PROJECTS_URL, launch  # noqa: E402

REGION_HOSTS = {
    "us": "ads.us.tiktok.com",
    "eu": "ads-useast2a.tiktok.com",
    "row": "ads.tiktok.com",
}

REGION_LABELS = {"us": "United States", "eu": "Europe", "row": "Other regions"}

LIST_HOST = "ads.tiktok.com"
LIST_PATH = "/CreativeOne/OrderQuery/PartnerCampaignList"
STATUS_FILTER = "30,31,33,40,35,36,60,54,34,55"  # every status the UI asks for
SOLUTION_TYPE = "6"  # creator marketing


def _settle(page, quiet: float = 4, max_wait: float = 90) -> str:
    last, stable, start = page.url, 0.0, time.time()
    while time.time() - start < max_wait:
        time.sleep(1)
        try:
            cur = page.url
        except Exception:
            continue
        if cur == last:
            stable += 1
            if stable >= quiet:
                return cur
        else:
            last, stable = cur, 0
    return page.url


def _safe_eval(page, js, arg=None, tries: int = 5):
    for _ in range(tries):
        try:
            return page.evaluate(js, arg) if arg is not None else page.evaluate(js)
        except Exception as exc:
            if "Execution context" in str(exc) or "navigat" in str(exc).lower():
                _settle(page, quiet=3)
                continue
            raise
    return None


def wait_for_projects(page, timeout: int = 1800, quiet: bool = False) -> None:
    """Block until the projects table renders. The user may need to clear a challenge."""
    start = time.time()
    announced = False
    while time.time() - start < timeout:
        url = page.url
        if "/ac/page/verify" in url or "/login" in url:
            if not announced:
                print(
                    "[tto] ACTION NEEDED: TikTok is asking for verification.\n"
                    "      Complete it in the browser window — this script resumes automatically.",
                    file=sys.stderr,
                    flush=True,
                )
                announced = True
        else:
            try:
                body = page.inner_text("body")
            except Exception:
                body = ""
            if "Creator marketing" in body and "Project name" in body:
                print("[tto] projects page ready", flush=True)
                return
        if not quiet and int(time.time() - start) % 30 < 2:
            print(f"[tto] waiting… url={url[:90]}", flush=True)
        time.sleep(2)
    raise TimeoutError("projects page never rendered — check the browser window")


LIST_JS = """async (args) => {
  // Return RAW text, not parsed JSON: campaignID is a 19-digit integer and
  // JSON.parse inside the page would silently round it (Number.MAX_SAFE_INTEGER
  // is 16 digits). Python parses it with exact integers instead.
  const pages = [];
  for (let p = 1; p <= args.maxPages; p++) {
    const url = `https://${args.host}${args.path}?limit=${args.limit}&page=${p}`
      + `&partnerCampaignStatus=${args.status}&solutionType=${args.solution}`;
    const r = await fetch(url, {credentials: 'include'});
    if (!r.ok) return {error: r.status, pages};
    const txt = await r.text();
    pages.push(txt);
    let hasMore = false;
    try { hasMore = !!(JSON.parse(txt).pagination || {}).hasMore; } catch (e) { hasMore = false; }
    if (!hasMore) break;
  }
  return {pages};
}"""

COUNT_JS = """async (args) => {
  const out = {};
  const queue = [];
  for (const id of args.ids) for (const [region, host] of Object.entries(args.hosts)) queue.push({id, region, host});

  async function one(job) {
    const url = `https://${job.host}/CreativeOne/OrderQuery/PartnerGetCampaignOverview?campaignID=${job.id}`;
    try {
      const r = await fetch(url, {credentials: 'include'});
      if (!r.ok) return {id: job.id, region: job.region, error: r.status};
      const d = await r.json();
      const sub = d.subPageCnt || {};
      const n = typeof sub.videosListTotalCount === 'number' ? sub.videosListTotalCount : null;
      return {id: job.id, region: job.region, count: n};
    } catch (e) {
      return {id: job.id, region: job.region, error: String(e).slice(0, 60)};
    }
  }

  const workers = Array.from({length: args.concurrency}, async () => {
    while (queue.length) {
      const job = queue.shift();
      const res = await one(job);
      (out[res.id] = out[res.id] || {})[res.region] = res.error ? null : res.count;
      if (res.error) (out[res.id]._errors = out[res.id]._errors || []).push(res.region + ':' + res.error);
    }
  });
  await Promise.all(workers);
  return out;
}"""


def fetch_campaign_list(page) -> list[dict]:
    res = _safe_eval(
        page,
        LIST_JS,
        {"host": LIST_HOST, "path": LIST_PATH, "limit": 50, "maxPages": 20,
         "status": STATUS_FILTER, "solution": SOLUTION_TYPE},
    )
    if not res or "pages" not in res:
        raise RuntimeError(f"campaign list fetch failed: {res}")
    if res.get("error"):
        print(f"[tto] list returned {res['error']} after {len(res['pages'])} pages", flush=True)

    rows = []
    for text in res["pages"]:
        data = json.loads(text)  # exact integer parsing on the Python side
        for c in data.get("campaignList") or []:
            b = c.get("basicInfo") or {}
            rows.append(
                {
                    "id": str(b.get("campaignID")),  # keep as string end to end
                    "name": b.get("campaignName"),
                    "country": b.get("countryCode"),
                    "status": b.get("partnerCampaignStatus"),
                }
            )
    return rows


def fetch_video_counts(page, campaign_ids: list[str], concurrency: int = 6) -> dict[str, dict]:
    ids = [str(i) for i in campaign_ids]
    if not ids:
        return {}
    res = _safe_eval(page, COUNT_JS, {"ids": ids, "hosts": REGION_HOSTS, "concurrency": concurrency})
    if res is None:
        raise RuntimeError("video count fetch failed")
    return res


def fetch_counts(cfg: dict, campaign_ids: list[str] | None = None,
                 channel: str | None = "chrome", ready_timeout: int = 1800) -> dict:
    pw, ctx = launch(headless=False, channel=channel)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(PROJECTS_URL, wait_until="domcontentloaded", timeout=90_000)
        wait_for_projects(page, timeout=ready_timeout)

        campaigns = fetch_campaign_list(page)
        names = {c["id"]: c["name"] for c in campaigns}
        print(f"[tto] {len(campaigns)} campaigns in the list", flush=True)

        ids = [str(i) for i in campaign_ids] if campaign_ids else [c["id"] for c in campaigns]
        counts = fetch_video_counts(page, ids)
        found = sum(1 for v in counts.values() if any(isinstance(x, int) and x > 0 for x in v.values()))
        print(f"[tto] fetched counts for {len(counts)} campaigns ({found} with videos posted)", flush=True)

        out_dir = Path(__file__).resolve().parent.parent / "probe_out"
        out_dir.mkdir(exist_ok=True)
        (out_dir / "tto_counts.json").write_text(
            json.dumps({"counts": counts, "names": names}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        return {"counts": counts, "names": names, "campaigns": campaigns}
    finally:
        try:
            ctx.close()
        except Exception:
            pass
        pw.stop()


def fetch_by_ids(cfg: dict, campaign_ids: list[str], channel: str | None = "chrome",
                 ready_timeout: int = 1800) -> dict:
    """One browser session: read the campaign list, resolve ids, fetch counts.

    The sheet's U column ("Campaign ID") is the authoritative key. Matching on
    project name is not safe — 26 campaign names in the 2026-12 list are shared
    by more than one campaign.

    Returns {'counts': {id: {us, eu, row}}, 'names': {id: name}, 'missing': [ids]}.
    """
    wanted = [str(i).strip() for i in campaign_ids if str(i).strip()]
    wanted = list(dict.fromkeys(wanted))

    pw, ctx = launch(headless=False, channel=channel)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    try:
        page.goto(PROJECTS_URL, wait_until="domcontentloaded", timeout=90_000)
        wait_for_projects(page, timeout=ready_timeout)

        campaigns = fetch_campaign_list(page)
        known = {c["id"]: c for c in campaigns}
        print(f"[tto] {len(campaigns)} campaigns in the list, {len(wanted)} ids wanted", flush=True)

        resolved = [i for i in wanted if i in known]
        missing = [i for i in wanted if i not in known]
        print(f"[tto] resolved {len(resolved)}, missing {len(missing)}", flush=True)
        if missing:
            print("[tto] ids not in the campaign list: " + ", ".join(missing[:10]), flush=True)

        counts = fetch_video_counts(page, resolved)
        print(f"[tto] counts fetched for {len(counts)} campaigns", flush=True)

        out_dir = Path(__file__).resolve().parent.parent / "probe_out"
        out_dir.mkdir(exist_ok=True)
        (out_dir / "tto_by_id.json").write_text(
            json.dumps({"counts": counts, "names": {i: known[i]["name"] for i in resolved},
                        "missing": missing}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        return {
            "counts": counts,
            "names": {i: known[i]["name"] for i in resolved},
            "campaigns": {i: known[i] for i in resolved},
            "missing": missing,
        }
    finally:
        try:
            ctx.close()
        except Exception:
            pass
        pw.stop()