#!/usr/bin/env bash
# Tell Alexa about every virtual sensor right now (adds new ones, e.g. Fajr Trigger,
# without waiting for "Alexa, discover devices").
set -euo pipefail
REGION=us-east-1
FN=$(aws cloudformation describe-stacks --region $REGION --stack-name halifax-azan \
      --query "Stacks[0].Outputs[?OutputKey=='TriggerFunctionName'].OutputValue" --output text)
out=$(mktemp)
aws lambda invoke --region $REGION --function-name "$FN" --cli-binary-format raw-in-base64-out \
  --payload '{"action": "sync_devices"}' "$out" >/dev/null
cat "$out"; echo
rm -f "$out"
