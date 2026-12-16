#!/usr/bin/env bash
# Upload audio/azan.mp3 and audio/fajr.mp3 to the private S3 bucket, then refresh
# the CloudFront cache so Alexa gets the new files.
set -euo pipefail
cd "$(dirname "$0")/.."
REGION=us-east-1
out() { aws cloudformation describe-stacks --region $REGION --stack-name halifax-azan \
          --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
BUCKET=$(out AudioBucketName); DIST=$(out AudioDistributionId); BASE=$(out AudioBaseUrl)

for f in azan fajr; do
  file="audio/$f.mp3"
  [[ -f "$file" ]] || { echo "Missing $file (see audio/README.md)" >&2; exit 1; }
  if command -v ffprobe >/dev/null; then
    info=$(ffprobe -v error -select_streams a:0 -show_entries stream=codec_name,sample_rate,channels,bit_rate -of csv=p=0 "$file")
    echo "$file: $info (codec,sample_rate,channels,bit_rate)"
    [[ "$info" == mp3,24000,1,48000 ]] || echo "  note: not mono/24kHz/48kbps; run scripts/convert_audio.sh for best compatibility"
  fi
  aws s3 cp --region $REGION "$file" "s3://$BUCKET/$f.mp3" \
    --content-type audio/mpeg --cache-control "public, max-age=86400" --only-show-errors
done

aws cloudfront create-invalidation --distribution-id "$DIST" --paths /azan.mp3 /fajr.mp3 \
  --query 'Invalidation.Id' --output text >/dev/null
echo "Uploaded. Alexa will stream:"
echo "  $BASE/azan.mp3"
echo "  $BASE/fajr.mp3"
for f in azan fajr; do
  code=$(curl -s -o /dev/null -w '%{http_code}' -I "$BASE/$f.mp3")
  echo "  HTTPS check $f.mp3 -> $code"
done
