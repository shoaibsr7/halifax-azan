#!/usr/bin/env bash
# Test speakers one at a time: for N minutes (default 10) every routine plays the
# short test ping instead of the adhan. Then in the Alexa app open each routine
# and tap the play button.
#   scripts/test_window.sh        # 10 minutes
#   scripts/test_window.sh 5
#   scripts/test_window.sh off    # end early
set -euo pipefail
REGION=us-east-1
FN=$(aws cloudformation describe-stacks --region $REGION --stack-name halifax-azan \
      --query "Stacks[0].Outputs[?OutputKey=='TriggerFunctionName'].OutputValue" --output text)
if [[ "${1:-}" == off ]]; then payload='{"action":"disarm_test"}'; else payload="{\"action\":\"arm_test\",\"minutes\":${1:-10}}"; fi
out=$(mktemp)
aws lambda invoke --region $REGION --function-name "$FN" --cli-binary-format raw-in-base64-out --payload "$payload" "$out" >/dev/null
cat "$out"; echo; rm -f "$out"
