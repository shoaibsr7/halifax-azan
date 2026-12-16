#!/usr/bin/env bash
# Print today's five schedules (or another date's) without creating anything.
#   scripts/dry_run.sh
#   scripts/dry_run.sh --date 2027-03-14
#   AZAN_METHOD=15 scripts/dry_run.sh       # try another calculation method
set -euo pipefail
cd "$(dirname "$0")/.."
# Load saved settings (city, method, ...) if present
[[ -f config.env ]] && set -a && source config.env && set +a
PY=.venv/bin/python; [[ -x $PY ]] || PY=python3.12
PYTHONPATH=src exec "$PY" -m azan.scheduler --dry-run "$@"
