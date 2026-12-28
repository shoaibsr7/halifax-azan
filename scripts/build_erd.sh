#!/usr/bin/env bash
# Render the diagram in docs/ERD.md to docs/erd.png (needs Node and Google Chrome).
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
sed -n '/^```mermaid$/,/^```$/p' docs/ERD.md | sed '1d;$d' > "$tmp/erd.mmd"
echo '{"theme":"neutral","er":{"layoutDirection":"LR"}}' > "$tmp/config.json"
export PUPPETEER_SKIP_DOWNLOAD=1 PUPPETEER_EXECUTABLE_PATH="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
npx --yes @mermaid-js/mermaid-cli@11 -i "$tmp/erd.mmd" -o docs/erd.png -c "$tmp/config.json" -b white -s 2 -w 2400 --quiet
echo "Wrote docs/erd.png"
