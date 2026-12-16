# Audio

Put **your own** recordings here. This project never downloads azan audio from the internet.

| File | Played for |
|---|---|
| `azan.mp3` | Dhuhr, Asr, Maghrib, Isha (and manual "play azan") |
| `fajr.mp3` | Fajr |

MP3s are git-ignored, so they're never committed.

## Convert to an Alexa-friendly MP3 (mono, 24 kHz, 48 kbps)

Run the helper script on any input format (m4a, wav, mp3, mp4…):

```bash
scripts/convert_audio.sh ~/path/to/my-azan.m4a azan
scripts/convert_audio.sh ~/path/to/my-fajr.wav fajr
```

Or run ffmpeg yourself:

```bash
ffmpeg -i input.m4a -vn -ac 1 -ar 24000 -codec:a libmp3lame -b:a 48k -map_metadata -1 audio/azan.mp3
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
- uploads both files to the stack's private bucket;
- clears the CloudFront cache;
- prints the HTTPS URLs and checks they return `200`.

Run it again any time you replace a recording.
