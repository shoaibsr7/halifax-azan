"""Small DynamoDB-backed state store (single table, partition key "pk").

Items:
  pk="tokens"        Alexa event-gateway access/refresh tokens from AcceptGrant
  pk="sensor#<id>"   current detectionState of each virtual contact sensor
  pk="last_trigger"  which prayer fired most recently, and whether it was stopped (read by the custom skill)
"""
from __future__ import annotations

import os
import time
from decimal import Decimal


class StateStore:
    def __init__(self, table=None, table_name: str | None = None):
        if table is None:
            import boto3

            table = boto3.resource("dynamodb").Table(table_name or os.environ["STATE_TABLE"])
        self.table = table

    def _get(self, pk: str) -> dict | None:
        item = self.table.get_item(Key={"pk": pk}, ConsistentRead=True).get("Item")
        if item:
            item = {k: (int(v) if isinstance(v, Decimal) else v) for k, v in item.items()}
        return item

    # tokens -----------------------------------------------------------
    def get_tokens(self) -> dict | None:
        return self._get("tokens")

    def put_tokens(self, access_token: str, refresh_token: str, expires_in: int, now: float | None = None) -> dict:
        now = now if now is not None else time.time()
        item = {
            "pk": "tokens",
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": int(now + int(expires_in)),
            "updated_at": int(now),
        }
        self.table.put_item(Item=item)
        return item

    def delete_tokens(self) -> None:
        self.table.delete_item(Key={"pk": "tokens"})

    # sensor state -----------------------------------------------------
    def get_sensor_state(self, endpoint_id: str = "azan-trigger") -> str:
        item = self._get(f"sensor#{endpoint_id}")
        return item["state"] if item else "NOT_DETECTED"

    def set_sensor_state(self, state: str, now: float | None = None, endpoint_id: str = "azan-trigger") -> None:
        self.table.put_item(Item={"pk": f"sensor#{endpoint_id}", "state": state, "updated_at": int(now or time.time())})

    # last trigger -----------------------------------------------------
    def record_trigger(self, prayer: str, now: float | None = None, test_sound: bool = False) -> None:
        self.table.put_item(Item={"pk": "last_trigger", "prayer": prayer, "at": int(now or time.time()),
                                  "test_sound": bool(test_sound)})

    def arm_test(self, minutes: int, now: float | None = None) -> int:
        """Make every routine play the test ping (instead of the adhan) for `minutes`."""
        now = int(now or time.time())
        until = now + int(minutes) * 60
        self.table.put_item(Item={"pk": "last_trigger", "prayer": "Dhuhr", "at": now,
                                  "test_sound": True, "test_until": until})
        return until

    def mark_stopped(self, now: float | None = None) -> int:
        """Stop pressed: speakers that ask for this azan late get silence. The next prayer clears it."""
        now = int(now or time.time())
        self.table.update_item(Key={"pk": "last_trigger"}, UpdateExpression="SET stopped_at = :t",
                               ExpressionAttributeValues={":t": now})
        return now

    def last_trigger(self) -> dict | None:
        return self._get("last_trigger")
