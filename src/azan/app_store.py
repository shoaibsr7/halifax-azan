"""Storage for the phone app, in its own table so app traffic can't throttle the azan.

Items:
  pk="settings"  mute_<Prayer> (bool) and name_<speaker id> (str)
  pk="login"     failed passcode attempts in the current window
  pk="history"   JSON of finished days, so old logs are read only once
  pk="times#<date>"  cached prayer times
"""
from __future__ import annotations

import json
import logging
import os
from decimal import Decimal

from .config import PRAYERS

log = logging.getLogger()


class AppStore:
    def __init__(self, table=None):
        if table is None:
            import boto3
            from botocore.config import Config

            cfg = Config(connect_timeout=2, read_timeout=2, retries={"max_attempts": 2})
            table = boto3.resource("dynamodb", config=cfg).Table(os.environ["APP_TABLE"])
        self.table = table

    def _get(self, pk: str) -> dict:
        item = self.table.get_item(Key={"pk": pk}, ConsistentRead=True).get("Item") or {}
        return {k: (int(v) if isinstance(v, Decimal) else v) for k, v in item.items()}

    def _set(self, pk: str, field: str, value) -> None:
        self.table.update_item(Key={"pk": pk}, UpdateExpression="SET #f = :v",
                               ExpressionAttributeNames={"#f": field}, ExpressionAttributeValues={":v": value})

    # settings -----------------------------------------------------------
    def settings(self) -> dict:
        item = self._get("settings")
        return {
            "muted": [p for p in PRAYERS if item.get(f"mute_{p}")],
            "names": {k[5:]: v for k, v in item.items() if k.startswith("name_")},
        }

    def set_muted(self, prayer: str, muted: bool) -> None:
        self._set("settings", f"mute_{prayer}", bool(muted))

    def set_name(self, speaker: str, name: str) -> None:
        self._set("settings", f"name_{speaker}", name)

    # login throttling ---------------------------------------------------
    def login_failures(self, window: int) -> int:
        item = self._get("login")
        return int(item.get("count", 0)) if item.get("window") == window else 0

    def add_login_failure(self, window: int) -> None:
        self.table.put_item(Item={"pk": "login", "window": window, "count": self.login_failures(window) + 1})

    # caches ---------------------------------------------------------------
    def history(self) -> dict:
        return json.loads(self._get("history").get("days", "{}"))

    def put_history(self, days: dict) -> None:
        self.table.put_item(Item={"pk": "history", "days": json.dumps(days)})

    def times(self, day: str) -> dict | None:
        raw = self._get(f"times#{day}").get("times")
        return json.loads(raw) if raw else None

    def put_times(self, day: str, times: dict, expires: int) -> None:
        self.table.put_item(Item={"pk": f"times#{day}", "times": json.dumps(times), "ttl": expires})


def is_muted(prayer: str, store=None) -> bool:
    """Whether this prayer is switched off in the app. Any problem means "no": play the azan."""
    if store is None and not os.environ.get("APP_TABLE"):
        return False
    try:
        return prayer in (store or AppStore()).settings()["muted"]
    except Exception as err:  # noqa: BLE001 - the app must never silence a prayer by accident
        log.warning("Could not read app settings, playing anyway: %s", err)
        return False
