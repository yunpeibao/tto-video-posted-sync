"""Minimal Feishu (Lark) sheets client — tenant token, read, batch write.

Only the two calls this skill needs: read a range, write numbers back.
Uses urllib so the exported skill has zero third-party dependencies on the
Feishu side.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://open.feishu.cn/open-apis"


def _post(url: str, body: dict, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers=headers, method="POST"
    )
    try:
        return json.loads(urllib.request.urlopen(req, timeout=30).read())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"feishu {url.split('/open-apis')[-1]}: {exc.read().decode()[:300]}")


def _get(url: str, token: str) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=40).read())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"feishu {url.split('/open-apis')[-1]}: {exc.read().decode()[:300]}")


class Feishu:
    def __init__(self, app_id: str, app_secret: str):
        self.app_id = app_id
        self.app_secret = app_secret
        self._token: str | None = None

    @property
    def token(self) -> str:
        if not self._token:
            res = _post(
                f"{BASE}/auth/v3/tenant_access_token/internal",
                {"app_id": self.app_id, "app_secret": self.app_secret},
            )
            if not res.get("tenant_access_token"):
                raise RuntimeError(f"tenant token failed: {res}")
            self._token = res["tenant_access_token"]
        return self._token

    def read(self, spreadsheet_token: str, range_a1: str) -> list[list]:
        """Return raw cell objects. cell["text"] is the display string."""
        url = (
            f"{BASE}/sheets/v2/spreadsheets/{spreadsheet_token}/values/"
            f"{urllib.parse.quote(range_a1)}"
        )
        res = _get(url, self.token)
        return res.get("data", {}).get("valueRange", {}).get("values") or []

    def write(self, spreadsheet_token: str, updates: list[tuple[str, list[list]]]) -> dict:
        """updates: [(range_a1, [[value], ...]), ...] — one request for all of them."""
        if not updates:
            return {}
        body = {
            "valueRanges": [
                {"range": rng, "values": values} for rng, values in updates
            ]
        }
        return _post(
            f"{BASE}/sheets/v2/spreadsheets/{spreadsheet_token}/values_batch_update",
            body,
            self.token,
        )


def cell_text(cell) -> str:
    """Cells arrive as {"type": .., "text": ..} or as bare scalars."""
    if isinstance(cell, dict):
        return str(cell.get("text", "") or "")
    return "" if cell is None else str(cell)