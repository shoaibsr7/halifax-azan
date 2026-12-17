# Audio

Put **your own** recordings here. This project never downloads azan audio from the internet.

| File | Played for |
|---|---|
| `fajr.mp3` | Fajr only (the Fajr adhan, with *as-salatu khayrun min an-nawm*) |
| `azan1.mp3` | Dhuhr, Asr, Maghrib, Isha: rotated with azan2 |
| `azan2.mp3` | Dhuhr, Asr, Maghrib, Isha: rotated with azan1 |
| `test.mp3` | Speaker tests only (`scripts/test_now.py`): a short ping. If missing, `upload_audio.sh` generates a beep. |

**How the rotation works.** Consecutive prayers alternate between the two recordings, and the pattern shifts by one each day. Over time, each recording plays at every prayer equally often. You can use more than two: name them azan3.mp3 and so on, list them in `AZAN_FILES` in template.yaml, and add them to `FILES` in scripts/upload_audio.sh.

**Length limit:** every file plays as spoken-reply audio (the method that works from routines on every speaker, Echo and Sonos), so each must be **under 240 seconds**. `scripts/convert_audio.sh <file> <name> fit` shortens the pauses between phrases to fit without dropping any words; the committed `fajr.mp3` was made that way (253 s → 236 s).

The MP3s in this folder are committed to the repo: the originals and the converted files the skill plays. To use different recordings, convert your own over them with `scripts/convert_audio.sh` and re-run `scripts/upload_audio.sh`.

## Convert to an Alexa-friendly MP3 (mono, 24 kHz, 48 kbps)

Run the helper script on any input format (m4a, wav, mp3, mp4…):

```bash
scripts/convert_audio.sh ~/path/to/fajr-adhan.m4a fajr
scripts/convert_audio.sh ~/path/to/adhan-a.m4a azan1
scripts/convert_audio.sh ~/path/to/adhan-b.m4a azan2
```

Or run ffmpeg yourself:

```bash
ffmpeg -i input.m4a -vn -ac 1 -ar 24000 -codec:a libmp3lame -b:a 48k -map_metadata -1 audio/azan1.mp3
```

- `-ac 1`: mono
- `-ar 24000`: 24 kHz sample rate
- `-b:a 48k`: 48 kbps constant bitrate
- `-vn`, `-map_metadata -1`: drop cover art and tags, which can stop playback

A 3–4 minute azan comes out at about 1–1.5 MB.

## Upload to S3 (served through CloudFront over HTTPS)

```bash
scripts/upload_audio.sh
```

The script:
- checks each file's format;
- uploads all three files to the stack's private bucket;
- clears the CloudFront cache;
- prints the HTTPS URLs and checks they return `200`.

Run it again any time you replace a recording.

**Too long?** Add a maximum length in seconds: `scripts/convert_audio.sh "long.mp3" azan1 235` cuts it with a 4-second fade-out.
