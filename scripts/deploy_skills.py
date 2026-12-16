#!/usr/bin/env python3
"""Create/update both Alexa skills with the ASK CLI (SMAPI), wire them to the
deployed Lambdas, store the smart home skill's messaging credentials in SSM,
configure LWA account linking, and lock the Lambdas to the skill IDs.

Prerequisites (see SETUP.md):
  * `sam deploy` has created the halifax-azan stack
  * `ask configure` has been run (ASK CLI signed in to your developer account)
  * scripts/store_lwa_secret.sh has put the LWA security profile into SSM

Secrets are only ever moved between SMAPI/SSM in memory or via a 0600 temp file
that is deleted immediately; nothing secret is printed or written to the repo.
Skill IDs (not secret) are cached in .skills.json, tagged with the AWS account they
belong to; a copy from another account is ignored, so a fresh clone starts clean.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT / ".skills.json"
REGION = "us-east-1"
LOCALES = ("en-CA", "en-US")


def ask_bin() -> str:
    found = shutil.which("ask") or str(Path.home() / ".npm-global/bin/ask")
    if not Path(found).exists():
        sys.exit("ASK CLI not found. Install it: npm install -g --prefix ~/.npm-global ask-cli")
    return found


def smapi(*args: str, quiet_errors: bool = False) -> dict:
    proc = subprocess.run([ask_bin(), "smapi", *args], capture_output=True, text=True)
    if proc.returncode != 0:
        detail = "(details hidden)" if quiet_errors else (proc.stderr or proc.stdout).strip()[-1500:]
        raise RuntimeError(f"ask smapi {args[0]} failed: {detail}")
    out = proc.stdout.strip()
    return json.loads(out) if out.startswith(("{", "[")) else {}


def private_tempfile(payload: dict) -> str:
    fd, path = tempfile.mkstemp(prefix="halifax-azan-", suffix=".json")
    os.fchmod(fd, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "w") as fh:
        json.dump(payload, fh)
    return path


def stack_outputs(cfn, stack: str) -> dict:
    stacks = cfn.describe_stacks(StackName=stack)["Stacks"]
    return {o["OutputKey"]: o["OutputValue"] for o in stacks[0].get("Outputs", [])}


def render_manifest(kind: str, outputs: dict) -> dict:
    text = (ROOT / "skill-packages" / kind / "skill.json").read_text()
    for key, value in outputs.items():
        text = text.replace("${" + key + "}", value)
    if "${" in text:
        sys.exit(f"Unresolved placeholder in {kind}/skill.json. Is the stack deployed?")
    return json.loads(text)


def wait_for(skill_id: str, resource: str, label: str, timeout: int = 180) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = smapi("get-skill-status", "-s", skill_id, "--resource", resource)
        node = status.get(resource, {})
        reqs = [node.get("lastUpdateRequest", {})] if "lastUpdateRequest" in node else \
            [v.get("lastUpdateRequest", {}) for v in node.values() if isinstance(v, dict)]
        states = {r.get("status") for r in reqs if r}
        if states and "IN_PROGRESS" not in states:
            errors = [e for r in reqs for e in (r.get("errors") or [])]
            if "FAILED" in states:
                sys.exit(f"{label} failed: {json.dumps(errors, indent=2)}")
            for w in [w for r in reqs for w in (r.get("warnings") or [])]:
                print(f"  warning: {w.get('message')}")
            print(f"  {label}: {', '.join(sorted(states))}")
            return
        time.sleep(3)
    sys.exit(f"Timed out waiting for {label}")


def upsert_skill(kind: str, manifest: dict, state: dict) -> str:
    key = f"{kind}SkillId"
    if state.get(key):
        path = private_tempfile(manifest)
        try:
            smapi("update-skill-manifest", "-s", state[key], "-g", "development", "--manifest", f"file:{path}")
        finally:
            os.unlink(path)
        print(f"Updated {kind} skill {state[key]}")
    else:
        path = private_tempfile({"vendorId": state["vendorId"], **manifest})
        try:
            state[key] = smapi("create-skill-for-vendor", "--manifest", f"file:{path}")["skillId"]
        finally:
            os.unlink(path)
        save_state(state)
        print(f"Created {kind} skill {state[key]}")
    wait_for(state[key], "manifest", f"{kind} manifest")
    return state[key]


def _aws_account() -> str:
    return boto3.client("sts").get_caller_identity()["Account"]


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {}
    state = json.loads(STATE_FILE.read_text())
    if state.get("awsAccountId") not in (None, _aws_account()):
        print("Ignoring .skills.json: it belongs to another AWS account (the repo owner's). "
              "Creating your own skills.")
        return {}
    return state


def save_state(state: dict) -> None:
    state["awsAccountId"] = _aws_account()
    STATE_FILE.write_text(json.dumps(state, indent=2) + "\n")


def get_param(ssm, name: str) -> str | None:
    try:
        return ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
    except ssm.exceptions.ParameterNotFound:
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stack", default="halifax-azan")
    ap.add_argument("--ssm-prefix", default="/halifax-azan")
    ap.add_argument("--no-redeploy", action="store_true", help="skip the final sam deploy that locks Lambdas to skill IDs")
    args = ap.parse_args()

    session = boto3.Session(region_name=REGION)
    ssm, cfn = session.client("ssm"), session.client("cloudformation")
    outputs = stack_outputs(cfn, args.stack)
    state = load_state()

    if not state.get("vendorId"):
        vendors = smapi("get-vendor-list").get("vendors", [])
        if not vendors:
            sys.exit("No Alexa developer vendor found. Run `ask configure` first.")
        state["vendorId"] = vendors[0]["id"]
        save_state(state)
    print(f"Vendor: {state['vendorId']}")

    # 1. Smart home skill (virtual contact sensor)
    sh_id = upsert_skill("smarthome", render_manifest("smarthome", outputs), state)

    # 2. Custom skill (AudioPlayer) + interaction model
    cu_id = upsert_skill("custom", render_manifest("custom", outputs), state)
    for locale in LOCALES:
        path = ROOT / "skill-packages/custom/interactionModels" / f"{locale}.json"
        smapi("set-interaction-model", "-s", cu_id, "-g", "development", "-l", locale, "--interaction-model", f"file:{path}")
    wait_for(cu_id, "interactionModel", "interaction model build", timeout=300)
    # Enable the custom skill for your own account (same as the console's
    # Test tab -> "Skill testing is enabled in: Development").
    smapi("set-skill-enablement", "-s", cu_id, "-g", "development")
    print("  custom skill enabled for testing on your account")

    # 3. Skill messaging credentials -> SSM SecureString (used by AcceptGrant + token refresh)
    creds = smapi("get-skill-credentials", "-s", sh_id, quiet_errors=True).get("skillMessagingCredentials", {})
    if creds.get("clientId") and creds.get("clientSecret"):
        for name, value in (("client_id", creds["clientId"]), ("client_secret", creds["clientSecret"])):
            ssm.put_parameter(Name=f"{args.ssm_prefix}/skill/{name}", Value=value, Type="SecureString", Overwrite=True)
        print("Stored smart home skill messaging credentials in SSM (SecureString).")
    else:
        print("WARNING: could not read skill messaging credentials; see TROUBLESHOOTING.md.")
    del creds

    # 4. Account linking with Login with Amazon
    lwa_id = get_param(ssm, f"{args.ssm_prefix}/lwa/client_id")
    lwa_secret = get_param(ssm, f"{args.ssm_prefix}/lwa/client_secret")
    if lwa_id and lwa_secret:
        request = {"accountLinkingRequest": {
            "type": "AUTH_CODE",
            "authorizationUrl": "https://www.amazon.com/ap/oa",
            "accessTokenUrl": "https://api.amazon.com/auth/o2/token",
            "accessTokenScheme": "HTTP_BASIC",
            "clientId": lwa_id,
            "clientSecret": lwa_secret,
            "scopes": ["profile:user_id"],
            "domains": [],
            "defaultTokenExpirationInSeconds": 3600,
        }}
        path = private_tempfile(request)
        try:
            smapi("update-account-linking-info", "-s", sh_id, "-g", "development",
                  "--account-linking-request", f"file:{path}", quiet_errors=True)
        finally:
            os.unlink(path)
            del request, lwa_secret
        info = smapi("get-account-linking-info", "-s", sh_id, "-g", "development").get("accountLinkingResponse", {})
        print("Account linking configured. Make sure these are in your LWA security profile's 'Allowed Return URLs':")
        # SMAPI may omit redirectUrls; they always follow this pattern per vendor.
        urls = info.get("redirectUrls") or [f"https://{host}/api/skill/link/{state['vendorId']}"
                                            for host in ("pitangui.amazon.com", "layla.amazon.com", "alexa.amazon.co.jp")]
        for url in urls:
            print(f"   {url}")
    else:
        print(f"SKIPPED account linking: {args.ssm_prefix}/lwa/client_id and client_secret are not in SSM yet.\n"
              "  Run scripts/store_lwa_secret.sh, then re-run this script.")

    # 5. Lock the Lambda permissions to these skill IDs
    if not args.no_redeploy:
        print("Re-deploying the stack with the skill IDs ...")
        # deploy.sh reads the skill IDs back from .skills.json
        subprocess.run(["bash", str(ROOT / "scripts/deploy.sh")], cwd=ROOT, check=True)

    print(f"\nDone.\n  Smart home skill: {sh_id}\n  Custom skill:     {cu_id}\n"
          "Next: enable 'Halifax Azan Trigger' in the Alexa app (SETUP.md step 8).")


if __name__ == "__main__":
    main()
