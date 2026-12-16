#!/usr/bin/env python3
"""Fire a sensor right now (via the deployed Trigger Lambda) to test your routines.

By default every speaker plays the short test ping (audio/test.mp3), not the adhan.

    .venv/bin/python scripts/test_now.py                          # Azan Trigger routines, ping
    .venv/bin/python scripts/test_now.py --prayer fajr            # Fajr Trigger routines, ping
    .venv/bin/python scripts/test_now.py --real-azan              # Azan Trigger, real adhan
    .venv/bin/python scripts/test_now.py --prayer fajr --real-azan
"""
from __future__ import annotations

import argparse
import base64
import json
import sys

import boto3
from botocore.config import Config

PRAYERS = ("fajr", "dhuhr", "asr", "maghrib", "isha")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prayer", default="dhuhr", choices=PRAYERS)
    ap.add_argument("--reset-after", type=int, default=10, help="seconds before the sensor resets (default 10)")
    ap.add_argument("--real-azan", action="store_true", help="play the real adhan instead of the test ping")
    ap.add_argument("--stack", default="halifax-azan")
    args = ap.parse_args()

    session = boto3.Session(region_name="us-east-1")
    outputs = {o["OutputKey"]: o["OutputValue"] for o in
               session.client("cloudformation").describe_stacks(StackName=args.stack)["Stacks"][0]["Outputs"]}
    fn = outputs["TriggerFunctionName"]
    lam = session.client("lambda", config=Config(read_timeout=150, retries={"max_attempts": 0}))

    sensor = "Fajr Trigger" if args.prayer == "fajr" else "Azan Trigger"
    sound = "the real adhan" if args.real_azan else "the test ping"
    print(f"Firing {sensor} ({args.prayer.capitalize()}) -> its routines should play {sound} within a few seconds.")
    print(f"(Waiting {args.reset_after}s for the sensor to reset...)")
    resp = lam.invoke(
        FunctionName=fn,
        InvocationType="RequestResponse",
        LogType="Tail",
        Payload=json.dumps({"prayer": args.prayer, "test": True, "test_sound": not args.real_azan,
                            "reset_after_seconds": args.reset_after}).encode(),
    )
    payload = json.loads(resp["Payload"].read() or b"null")
    if resp.get("FunctionError"):
        print("FAILED:", json.dumps(payload, indent=2))
        print("\nLog tail:\n" + base64.b64decode(resp.get("LogResult", "")).decode(errors="replace"))
        sys.exit(1)
    print("OK:", json.dumps(payload))


if __name__ == "__main__":
    main()
