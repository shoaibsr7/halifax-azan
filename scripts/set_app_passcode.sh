#!/usr/bin/env bash
# Choose (or change) the passcode for the phone app. Run this yourself: typing is
# hidden, and only a salted hash is stored (SSM SecureString). Changing it signs
# every phone out.
set -euo pipefail
PREFIX="${SSM_PREFIX:-/halifax-azan}"
read -r -s -p "New app passcode (at least 8 characters, hidden): " CODE; echo
[[ ${#CODE} -ge 8 ]] || { echo "Too short: use at least 8 characters." >&2; exit 1; }
read -r -s -p "Type it again: " AGAIN; echo
[[ "$CODE" == "$AGAIN" ]] || { echo "The two didn't match. Nothing was changed." >&2; exit 1; }
cd "$(dirname "$0")/.."
APP_PASSCODE="$CODE" PREFIX="$PREFIX" PYTHONPATH=src .venv/bin/python - <<'PY'
import json, os, secrets, boto3
from azan.app_api import hash_passcode
salt, rounds = secrets.token_hex(16), 600_000
value = {"salt": salt, "iterations": rounds, "hash": hash_passcode(os.environ["APP_PASSCODE"], salt, rounds),
         "session_key": secrets.token_hex(32)}
boto3.client("ssm", region_name="us-east-1").put_parameter(
    Name=f"{os.environ['PREFIX']}/app/auth", Value=json.dumps(value), Type="SecureString", Overwrite=True)
PY
unset CODE AGAIN
echo "Passcode saved. Open the app on your phone and sign in."
