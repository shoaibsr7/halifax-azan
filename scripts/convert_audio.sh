#!/usr/bin/env bash
# Convert your own recordings to Alexa-friendly MP3 (mono, 24 kHz, 48 kbps).
#   scripts/convert_audio.sh ~/Downloads/fajr-recording.m4a fajr    # Fajr only
#   scripts/convert_audio.sh ~/Downloads/azan-a.m4a azan1          # rotated for Dhuhr/Asr/Maghrib/Isha
#   scripts/convert_audio.sh ~/Downloads/azan-b.m4a azan2
# Optional third argument to make a long recording fit Alexa's 240-second limit:
#   fit  shorten long pauses between phrases to 1.8 s (keeps every word; best for adhans)
#        scripts/convert_audio.sh ~/Downloads/long-azan.mp3 fajr fit
#   N    cut the recording to at most N seconds, with a 4-second fade-out
#        scripts/convert_audio.sh ~/Downloads/long-azan.mp3 azan1 235
set -euo pipefail
[[ ($# -eq 2 || $# -eq 3) && "$2" =~ ^(fajr|test|azan[0-9]+)$ ]] || { echo "usage: $0 <input-file> fajr|azan1|azan2|test [fit|max-seconds]" >&2; exit 2; }
[[ $# -lt 3 || "$3" =~ ^[0-9]+$ || "$3" == fit ]] || { echo "third argument must be 'fit' or a whole number of seconds, e.g. 235" >&2; exit 2; }
command -v ffmpeg >/dev/null || { echo "ffmpeg is not installed: brew install ffmpeg" >&2; exit 1; }
out="$(dirname "$0")/../audio/$2.mp3"
trim=()
if [[ "${3:-}" == fit ]]; then
  trim=(-af "silenceremove=start_periods=1:start_threshold=-35dB:stop_periods=-1:stop_duration=1.8:stop_threshold=-30dB:stop_silence=1.8")
elif [[ $# -eq 3 ]]; then
  fade_start=$(( $3 > 4 ? $3 - 4 : 0 ))
  trim=(-t "$3" -af "afade=t=out:st=${fade_start}:d=4")
fi
ffmpeg -hide_banner -loglevel error -y -i "$1" -vn ${trim[@]+"${trim[@]}"} -ac 1 -ar 24000 -codec:a libmp3lame -b:a 48k -map_metadata -1 "$out"
secs=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$out" | cut -d. -f1)
echo "Wrote $out (${secs}s)"
if [[ "$2" =~ ^(azan[0-9]+|fajr)$ && $secs -ge 240 ]]; then
  echo "WARNING: ${secs}s is over Alexa's 240-second limit for this file; it won't play on Sonos and some Echos." >&2
  echo "         Re-run with:  $0 \"$1\" $2 fit   (or a maximum length, e.g. 235)" >&2
fi
