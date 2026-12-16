#!/usr/bin/env bash
# Invoke the deployed scheduler Lambda now.
#   scripts/run_scheduler.sh            create today's remaining schedules (safe to re-run)
#   scripts/run_scheduler.sh --dry-run  just show what it would create
#   scripts/run_scheduler.sh --list     list the schedules currently waiting to fire
set -euo pipefail
REGION=us-east-1
FN=$(aws cloudformation describe-stacks --region $REGION --stack-name halifax-azan \
      --query "Stacks[0].Outputs[?OutputKey=='SchedulerFunctionName'].OutputValue" --output text)

case "${1:-}" in
  --list)
    aws scheduler list-schedules --region $REGION --group-name halifax-azan \
      --query 'Schedules[].{Name:Name,State:State}' --output table
    exit 0 ;;
  --dry-run) payload='{"dry_run": true}' ;;
  "") payload='{}' ;;
  *) echo "usage: $0 [--dry-run|--list]" >&2; exit 2 ;;
esac

out=$(mktemp)
aws lambda invoke --region $REGION --function-name "$FN" --cli-binary-format raw-in-base64-out \
  --payload "$payload" "$out" >/dev/null
python3 -m json.tool "$out"
rm -f "$out"
