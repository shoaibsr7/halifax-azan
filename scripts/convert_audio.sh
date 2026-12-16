#!/usr/bin/env bash
# Convert your own recordings to Alexa-friendly MP3 (mono, 24 kHz, 48 kbps).
#   scripts/convert_audio.sh ~/Downloads/fajr-recording.m4a fajr    # Fajr only
#   scripts/convert_audio.sh ~/Downloads/azan-a.m4a azan1          # rotated for Dhuhr/Asr/Maghrib/Isha
#   scripts/convert_audio.sh ~/Downloads/azan-b.m4a azan2
set -euo pipefail
[[ $# -eq 2 && "$2" =~ ^(fajr|test|azan[0-9]+)$ ]] || { echo "usage: $0 <input-file> fajr|azan1|azan2|test" >&2; exit 2; }
command -v ffmpeg >/dev/null || { echo "ffmpeg is not installed: brew install ffmpeg" >&2; exit 1; }
out="$(dirname "$0")/../audio/$2.mp3"
ffmpeg -hide_banner -loglevel error -y -i "$1" -vn -ac 1 -ar 24000 -codec:a libmp3lame -b:a 48k -map_metadata -1 "$out"
echo "Wrote $out ($(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$out" | cut -d. -f1)s)"
