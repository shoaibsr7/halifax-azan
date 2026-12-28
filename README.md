<p align="center"><img src="branding/icon-512.png" width="160" alt="Halifax Azan logo"></p>

# Halifax Azan

Self-hosted azan on Alexa/Echo devices at the five daily prayer times. It uses no third-party azan apps: just your own AWS account, your own Amazon developer account and your own recordings.

```
00:05 America/Halifax                                At each prayer time
┌──────────────────┐   Aladhan API    ┌───────────────────────────┐
│ SchedulerFunction├─────────────────►│ 5 one-time EventBridge    │
│ (daily cron)     │  create 5 at()   │ schedules (self-deleting) │
└──────────────────┘  schedules       └─────────────┬─────────────┘
                                                    ▼
                                      ┌───────────────────────────┐  ChangeReport DETECTED
                                      │ TriggerFunction           ├───────────────────────►  Alexa Event Gateway
                                      │ (refreshes LWA token)     │  …30 s… NOT_DETECTED          │
                                      └───────────────────────────┘                               ▼
                                                                          "Azan Trigger" contact sensor opens
                                                                                                  │ routine (one per Echo)
                                                                                                  ▼
┌──────────────────┐ Discovery/AcceptGrant/ReportState    "ask halifax azan to play azan"
│ SmartHomeFunction│◄─── Smart home skill                              │
└──────────────────┘                                                   ▼
                                      ┌───────────────────────────┐  SSML <audio> (≤240 s)
                                      │ AzanSkillFunction         ├──────────► CloudFront (HTTPS) ─► private S3
                                      │ (custom skill)            │            fajr.mp3 / azan1+2.mp3
                                      └───────────────────────────┘
```

- **Speakers (this house):** Fajr plays **only on the bedroom Echo Dot**. Dhuhr, Asr, Maghrib and Isha play on the **Sonos Arc and three Sonos Era 300s**. Two virtual sensors (Azan Trigger, Fajr Trigger; a third, Azan Stop, is for the app's Stop button) and one Alexa routine per speaker make that split; see SETUP step 13.
- **Phone app:** a Stop button while an azan plays (needs a stop routine in the Alexa app), countdown, a switch for each prayer, test pings, and which speakers each adhan was sent to. It's a passcode-protected web app you add to the Home Screen; see SETUP steps 18 and 19.
- **Prayer times:** [Aladhan](https://aladhan.com/prayer-times-api) `timingsByCity`. The default is Halifax, Canada, ISNA (method 2), standard Asr. This matches Ummah Masjid Halifax's published start times within 0–2 minutes.
- **DST-safe:** "today" and every schedule are worked out in `America/Halifax` (EventBridge Scheduler time zones).
- **No secrets in code:** client IDs and secrets live in SSM Parameter Store (SecureString). Tokens are kept in DynamoDB.
- **Free tier:** see the cost table in [SETUP.md](SETUP.md#costs-and-risks).

## Use it on your own Alexa

Each person runs their **own copy**, with their own AWS account (free tier), their own Amazon developer account and their own recordings:

1. Get the code: clone or download this repo.
2. Follow **[SETUP.md](SETUP.md)** from step 1 (also as a printable PDF: [docs/SETUP.pdf](docs/SETUP.pdf); rebuild it with `.venv/bin/python scripts/build_pdf.py`). Set your city first if you're not in Halifax.
3. Add your recordings (`fajr.mp3`, `azan1.mp3`, `azan2.mp3`; see [audio/README.md](audio/README.md)) and create your routines.

Your copy is completely separate from anyone else's. Nothing about your Alexa account, tokens or audio is shared.

## Quick start

See **[SETUP.md](SETUP.md)** for the full click-by-click checklist and **[TROUBLESHOOTING.md](TROUBLESHOOTING.md)** when something doesn't play.

```bash
scripts/deploy.sh                                   # AWS stack (us-east-1)
scripts/dry_run.sh                                  # today's 5 schedules, nothing created
.venv/bin/python scripts/deploy_skills.py           # both Alexa skills via ASK CLI
.venv/bin/python scripts/test_now.py --prayer fajr  # fire the sensor now
.venv/bin/python -m pytest -q                       # unit tests
```

## Layout

See **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** for a diagram of the whole system, and **[docs/ERD.md](docs/ERD.md)** for the data model.

| Path | What |
|---|---|
| `template.yaml` | SAM: 5 Lambdas (Python 3.12, arm64), DynamoDB, S3 + CloudFront (OAC), scheduler group/role, optional budget |
| `src/azan/aladhan.py` | API call, retries, parsing (suffixes like `(ADT)`, time-zone/date checks) |
| `src/azan/scheduler.py` | Daily job + `--dry-run` CLI |
| `src/azan/trigger.py` | DETECTED → wait → NOT_DETECTED via the Event Gateway |
| `src/azan/tokens.py` | AcceptGrant code exchange, refresh-before-use |
| `src/azan/smarthome.py` | Smart home skill: Discovery, AcceptGrant, ReportState |
| `src/azan/skill.py` | Custom skill: plays the recording (SSML audio), Fajr vs. regular recording |
| `src/azan/app_api.py` | Phone app API: passcode, sessions, today's status, switches, pings |
| `src/azan/app_history.py` | Works out from the logs which speakers asked for each adhan |
| `src/azan/app_store.py` | The app's settings and caches (its own DynamoDB table) |
| `app/` | The phone app's screens (plain HTML, CSS and JavaScript) |
| `skill-packages/` | ASK manifests and interaction model (en-CA, en-US) |
| `scripts/` | deploy, deploy_skills, store_lwa_secret, dry_run, run_scheduler, test_now, convert_audio, upload_audio, upload_app, set_app_passcode, preview_app |
| `audio/` | The recordings (original MP3s and converted `fajr`/`azan1`/`azan2`/`test`) and instructions |
| `tests/` | pytest, with AWS mocked by botocore `Stubber` and the HTTP calls faked |
