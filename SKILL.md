---
name: tto-video-posted-sync
description: Sync "Video posted" counts from TikTok One for Partners (TTO) into the BlueFocus KOL tracker sheet. Use when the user asks to count videos posted per campaign, refresh the TTO column in the Q3/Q4 sheet, or reconcile project video counts across US / Europe / Other regions.
---

# TTO Video Posted Sync

Reads every TTO project's "Video posted" number across the three TikTok regions
(United States / Europe / Other regions) and writes the total into the sheet's
发布数量 column.

## What it actually does

One headed browser session does everything:

1. opens the persistent Chrome profile and waits until the projects table renders
   (if TikTok shows an email-verification challenge, the user clears it in the
   window — the script resumes on its own)
2. pulls the campaign list (612 Creator marketing projects as of 2026-12)
3. joins sheet rows to campaigns **by column U (Campaign ID)**, then fetches each
   campaign's video count from all three region hosts
4. prints a dry-run diff; `--apply` writes the total into column I

## Setup (once per machine)

```bash
uv run --with playwright python scripts/login.py
# a window opens — log in with the TikTok for Business account, then close it.

cp config.example.json config.json      # fill feishu_app_id / feishu_app_secret
```

No `playwright install` needed if Google Chrome is installed (channel defaults to
`chrome`). On a machine without Chrome:

```bash
uv run --with playwright python -m playwright install chromium
uv run --with playwright python scripts/sync.py --sheet Y26-Q3 --channel chromium
```

The Feishu app needs edit access to the wiki sheet. If it can read the wiki node
but not write, add the app as a collaborator on that wiki space.

## Commands

```bash
# dry run, whole sheet (safe — never writes)
uv run --with playwright python scripts/sync.py --sheet Y26-Q3

# one row, then commit it
uv run --with playwright python scripts/sync.py --sheet Y26-Q3 --only-name "Arknights" --apply

# one campaign id from column U
uv run --with playwright python scripts/sync.py --sheet Y26-Q3 --only-id 7694136494848311348 --apply

# recompute rows that already have a number
uv run --with playwright python scripts/sync.py --sheet Y26-Q4 --include-filled

# re-discover the endpoints if TikTok changes their frontend
uv run --with playwright python scripts/probe.py --list
uv run --with playwright python scripts/diag.py          # why is the page empty?
```

## Endpoints (verified 2026-12)

| purpose | request |
|---|---|
| campaign list | `GET {host}/CreativeOne/OrderQuery/PartnerCampaignList?limit=50&page=N&partnerCampaignStatus=30,31,33,40,35,36,60,54,34,55&solutionType=6` |
| video count | `GET {host}/CreativeOne/OrderQuery/PartnerGetCampaignOverview?campaignID=<U column id>` → `subPageCnt.videosListTotalCount` |

Region is carried by the **API host**, not a request parameter:

| region | host | page param |
|---|---|---|
| United States | `ads.us.tiktok.com` | `region=us_ttp` |
| Europe | `ads-useast2a.tiktok.com` | `region=eu_ttp` |
| Other regions | `ads.tiktok.com` | `region=row` |

An empty `subPageCnt` means the campaign is not enrolled in that region → count 0.

## Traps that cost real debugging time

- **Headless is blocked.** TikTok returns HTTP 403 on the document itself for
  headless Chromium and headless Chrome alike. Always headed.
- **campaignID is a 19-digit integer.** `JSON.parse` inside the page rounds it
  (`Number.MAX_SAFE_INTEGER` is 16 digits), silently producing IDs ending in
  `000`. The list is therefore fetched as raw text and parsed in Python.
  Never pass campaign IDs through JavaScript numbers.
- **Column U is the row key, not F and not D.** F holds a parent campaign id
  shared by up to 46 rows. Matching on the D project name is unreliable: 26
  campaign names in the list are shared by more than one campaign, and the
  first hit is often the wrong one (Taobao-TW row 4: by name 0, by U 1, sheet 1).
  U resolves 135/136 rows in Q3 and 52/52 in Q4.
- **Region switching via the URL param does not refetch the list**, but it does
  work for detail pages. The script uses the region hosts directly, so it does
  not depend on UI state at all.
- Rapid repeated browser launches trigger TikTok's verification challenge.
  One session, many requests — not many sessions.

## Output

Writes the **sum of the three regions** into column I as a number (the column is
plain numeric, no formulas). Rows where the name does not match a live campaign
are reported as `NOMATCH` and left alone.