"""Shared Playwright browser helpers: persistent profile + config loading.

The whole skill is built around one idea: reuse an authenticated browser
profile instead of transporting cookies. `login.py` creates the profile once,
`sync.py` / `probe.py` reopen it headless.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = SKILL_DIR / "config.json"
CONFIG_EXAMPLE = SKILL_DIR / "config.example.json"

PROFILE_DIR = Path(os.environ.get("TTO_PROFILE_DIR", Path.home() / ".tto-agent" / "profile"))

PROJECTS_URL = "https://ads.tiktok.com/creative/forpartners/campaigns"


def load_config() -> dict:
    """config.json, falling back to config.example.json so --dry-run works out of the box."""
    path = CONFIG_PATH if CONFIG_PATH.exists() else CONFIG_EXAMPLE
    if not path.exists():
        raise SystemExit(
            f"missing config: copy {CONFIG_EXAMPLE.name} -> {CONFIG_PATH.name} and fill it in"
        )
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)

    # Secrets may also live in env, which wins over the file.
    env_map = {
        "feishu_app_id": "FEISHU_APP_ID",
        "feishu_app_secret": "FEISHU_APP_SECRET",
    }
    for key, env_name in env_map.items():
        if os.environ.get(env_name):
            cfg[key] = os.environ[env_name]

    # Last resort: the local secrets file used by other skills on this machine.
    secrets = Path.home() / ".kol-agent" / "secrets.env"
    if secrets.exists():
        kv = {}
        for line in secrets.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                kv[k.strip()] = v.strip().strip('"').strip("'")
        for key, env_name in env_map.items():
            if not cfg.get(key) and kv.get(env_name):
                cfg[key] = kv[env_name]

    for key in ("feishu_app_id", "feishu_app_secret", "spreadsheet_token"):
        if not cfg.get(key):
            raise SystemExit(f"config missing required key: {key}")
    return cfg


def launch(headless: bool = True, channel: str | None = None):
    """Open the persistent profile.

    channel: "chrome" uses the locally installed Google Chrome (no download);
             "chromium" uses Playwright's bundled build (`playwright install chromium`).
             None lets Playwright pick.
    """
    from playwright.sync_api import sync_playwright

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    pw = sync_playwright().start()
    kwargs = {
        "user_data_dir": str(PROFILE_DIR),
        "headless": headless,
        "args": ["--disable-blink-features=AutomationControlled"],
        "viewport": {"width": 1440, "height": 900},
    }
    if channel:
        kwargs["channel"] = channel
    try:
        ctx = pw.chromium.launch_persistent_context(**kwargs)
    except Exception:
        # Requested channel not installed on this machine: fall back to bundled chromium.
        if channel and channel != "chromium":
            kwargs.pop("channel", None)
            ctx = pw.chromium.launch_persistent_context(**kwargs)
        else:
            pw.stop()
            raise
    return pw, ctx