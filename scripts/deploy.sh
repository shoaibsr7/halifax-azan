#!/usr/bin/env bash
# Build and deploy the SAM stack to us-east-1.
# Skill IDs are read from .skills.json (written by deploy_skills.py) so a plain
# redeploy never loosens the Lambda permissions.
# Optional overrides via environment variables:
#   AZAN_CITY, AZAN_COUNTRY, AZAN_TIMEZONE, AZAN_METHOD, AZAN_SCHOOL, AZAN_TUNE, BUDGET_EMAIL, BUDGET_LIMIT
set -euo pipefail
cd "$(dirname "$0")/.."
# Load saved settings (city, method, ...) if present
[[ -f config.env ]] && set -a && source config.env && set +a

overrides=()
# .skills.json is in the repo; only use it if it belongs to this AWS account.
me=$(aws sts get-caller-identity --query Account --output text)
owner=$(python3 -c 'import json;print(json.load(open(".skills.json")).get("awsAccountId",""))' 2>/dev/null || true)
if [[ -f .skills.json && "$owner" == "$me" ]]; then
  sh_id=$(python3 -c 'import json;print(json.load(open(".skills.json")).get("smarthomeSkillId",""))')
  cu_id=$(python3 -c 'import json;print(json.load(open(".skills.json")).get("customSkillId",""))')
  [[ -n "$sh_id" ]] && overrides+=("SmartHomeSkillId=$sh_id")
  [[ -n "$cu_id" ]] && overrides+=("CustomSkillId=$cu_id")
fi
[[ -n "${AZAN_CITY:-}" ]]    && overrides+=("City=$AZAN_CITY")
[[ -n "${AZAN_COUNTRY:-}" ]] && overrides+=("Country=$AZAN_COUNTRY")
[[ -n "${AZAN_METHOD:-}" ]]  && overrides+=("CalculationMethod=$AZAN_METHOD")
[[ -n "${AZAN_SCHOOL:-}" ]]  && overrides+=("AsrSchool=$AZAN_SCHOOL")
[[ -n "${AZAN_TUNE:-}" ]]    && overrides+=("TuneOffsets=$AZAN_TUNE")
[[ -n "${AZAN_TIMEZONE:-}" ]] && overrides+=("TimeZone=$AZAN_TIMEZONE")
[[ -n "${BUDGET_EMAIL:-}" ]] && overrides+=("BudgetEmail=$BUDGET_EMAIL")
[[ -n "${BUDGET_LIMIT:-}" ]] && overrides+=("BudgetLimitUsd=$BUDGET_LIMIT")

export SAM_CLI_TELEMETRY=0
sam validate --lint --region us-east-1
sam build
if ((${#overrides[@]})); then
  sam deploy --region us-east-1 --parameter-overrides "${overrides[@]}"
else
  sam deploy --region us-east-1
fi
