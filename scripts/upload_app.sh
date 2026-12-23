#!/usr/bin/env bash
# Publish the phone app's files (app/) and print its address. Run after deploy.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
REGION=us-east-1
out() { aws cloudformation describe-stacks --region $REGION --stack-name halifax-azan \
          --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
BUCKET=$(out AppBucketName); URL=$(out AppUrl)
put() { aws s3 cp --region $REGION "app/$1" "s3://$BUCKET/$1" --content-type "$2" --cache-control "$3" --only-show-errors; }
# "no-cache" = always check for a newer copy, so phones pick up changes at once.
put app.css "text/css; charset=utf-8" no-cache
put app.js "text/javascript; charset=utf-8" no-cache
put manifest.webmanifest application/manifest+json no-cache
put icon-180.png image/png "public, max-age=86400"
put icon-512.png image/png "public, max-age=86400"
put index.html "text/html; charset=utf-8" no-cache
echo "App published: $URL"
aws ssm get-parameter --region $REGION --name "${SSM_PREFIX:-/halifax-azan}/app/auth" --query Parameter.Name --output text >/dev/null 2>&1 \
  || echo "Next: run scripts/set_app_passcode.sh to choose its passcode."
