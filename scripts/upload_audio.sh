#!/usr/bin/env bash
# Upload audio/fajr.mp3, azan1.mp3, azan2.mp3 and test.mp3 (speaker-test ping) to the private S3 bucket, then refresh
# the CloudFront cache so Alexa gets the new files.
set -euo pipefail
cd "$(dirname "$0")/.."
REGION=us-east-1
out() { aws cloudformation describe-stacks --region $REGION --stack-name halifax-azan \
          --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
BUCKET=$(out AudioBucketName); DIST=$(out AudioDistributionId); BASE=$(out AudioBaseUrl)

FILES=(fajr azan1 azan2 test)
if [[ ! -f audio/test.mp3 ]]; then
  # No test sound supplied: make a neutral two-tone beep (with 2 s lead-in so
  # speakers waking from standby don't clip it).
  ffmpeg -hide_banner -loglevel error -y -f lavfi -i "sine=frequency=880:duration=0.25" -f lavfi -i "sine=frequency=1320:duration=0.35" \
    -filter_complex "[0][1]concat=n=2:v=0:a=1,adelay=2000:all=1" -ac 1 -ar 24000 -codec:a libmp3lame -b:a 48k audio/test.mp3
  echo "Generated audio/test.mp3 (test beep). Replace it with your own sound if you like: scripts/convert_audio.sh <file> test"
fi
for f in "${FILES[@]}"; do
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

# Skill icons (shown in the Alexa app)
for icon in icon-108 icon-512; do
  aws s3 cp --region $REGION "branding/$icon.png" "s3://$BUCKET/branding/$icon.png" \
    --content-type image/png --cache-control "public, max-age=86400" --only-show-errors
done

aws cloudfront create-invalidation --distribution-id "$DIST" --paths "/*" \
  --query 'Invalidation.Id' --output text >/dev/null
echo "Uploaded. Alexa will stream:"
for f in "${FILES[@]}"; do echo "  $BASE/$f.mp3"; done
for f in "${FILES[@]}"; do
  code=$(curl -s -o /dev/null -w '%{http_code}' -I "$BASE/$f.mp3")
  echo "  HTTPS check $f.mp3 -> $code"
done
