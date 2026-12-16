#!/usr/bin/env bash
# Store your Login with Amazon security profile's Client ID and Client Secret in
# SSM Parameter Store (SecureString). Run this yourself in a terminal: the secret
# is typed with echo off, is never written to disk, and is not shown on screen.
set -euo pipefail
PREFIX="${SSM_PREFIX:-/halifax-azan}"

read -r -p "LWA Client ID (amzn1.application-oa2-client....): " CLIENT_ID
read -r -s -p "LWA Client Secret (hidden): " CLIENT_SECRET; echo
[[ -n "$CLIENT_ID" && -n "$CLIENT_SECRET" ]] || { echo "Both values are required." >&2; exit 1; }

# Values reach Python through its environment and boto3 sends them straight to
# SSM, so they never appear on a command line (`ps`) or in shell history.
LWA_CLIENT_ID="$CLIENT_ID" LWA_CLIENT_SECRET="$CLIENT_SECRET" PREFIX="$PREFIX" \
  "$(dirname "$0")/../.venv/bin/python" - <<'PY'
import os, boto3
ssm = boto3.client("ssm", region_name="us-east-1")
prefix = os.environ["PREFIX"]
for name, env in (("client_id", "LWA_CLIENT_ID"), ("client_secret", "LWA_CLIENT_SECRET")):
    ssm.put_parameter(Name=f"{prefix}/lwa/{name}", Value=os.environ[env], Type="SecureString", Overwrite=True)
print(f"Stored {prefix}/lwa/client_id and {prefix}/lwa/client_secret (SecureString).")
PY
unset CLIENT_SECRET
