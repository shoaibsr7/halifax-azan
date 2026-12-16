# Halifax Azan setup

> **Setting up your own copy?** Everything here runs in *your* accounts: your AWS account, your Amazon developer account and your own recordings. Nothing is shared with whoever gave you this repo. Not in Halifax? Set your city before deploying, e.g. `AZAN_CITY=Toronto AZAN_COUNTRY=Canada AZAN_TIMEZONE=America/Toronto` (see "Prayer-time settings"). Check the result with `scripts/dry_run.sh` first.

Follow the steps in order. You can do the whole setup in one sitting, in about 45–60 minutes.
Everything runs in **your own** AWS account (region **us-east-1**) and **your own** Amazon developer account.

> **Golden rule:** your Amazon developer account must use the **same Amazon login as your Echo devices**.
> Skills that are still in development only work for that account.

---

## ☐ 1. Amazon developer account

1. Go to <https://developer.amazon.com> and click **Sign in**.
2. Sign in with the **same Amazon account your Echos are registered to**.
3. If you are asked to complete a developer profile, fill in the required fields and accept the terms. It's free.

## ☐ 2. Install the tools (macOS)

You need the AWS CLI, SAM CLI, ffmpeg, ASK CLI and Python 3.12. On a Mac with [Homebrew](https://brew.sh) and Node.js installed:

```bash
brew install awscli aws-sam-cli ffmpeg python@3.12
npm install -g --prefix ~/.npm-global ask-cli
echo 'export PATH="$HOME/.npm-global/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
```

Then set up the Python environment from the project folder:

```bash
cd ~/Codes/halifax-azan
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

Check that the AWS CLI works: `aws sts get-caller-identity` should print your account.

## ☐ 3. Sign the ASK CLI in to your developer account

Run this **in your own terminal**, because it opens a browser:

```bash
ask configure
```

- Choose a profile name: press Enter for `default`.
- A browser window opens. Sign in with your developer account and click **Allow**.
- When it asks **"Do you want to link your AWS account in order to host your Alexa skills?"**, answer **No**. SAM deploys the Lambdas instead.

## ☐ 4. Deploy the AWS stack

```bash
cd ~/Codes/halifax-azan
scripts/deploy.sh
```

This creates the following, all in us-east-1:
- 4 Lambdas
- a DynamoDB table
- a private S3 bucket behind CloudFront
- the daily 00:05 schedule
- IAM roles

Optional: add a **$1/month budget alarm**, which emails you if anything ever costs money:

```bash
BUDGET_EMAIL=you@example.com scripts/deploy.sh
```

Check the prayer times it will use:

```bash
scripts/dry_run.sh
scripts/dry_run.sh --date 2027-03-14    # the day DST starts
```

## ☐ 5. Add your azan recordings

Follow [audio/README.md](audio/README.md). In short:

```bash
scripts/convert_audio.sh ~/path/to/fajr-adhan.m4a fajr     # Fajr only
scripts/convert_audio.sh ~/path/to/adhan-a.m4a azan1        # rotated for the other four
scripts/convert_audio.sh ~/path/to/adhan-b.m4a azan2
scripts/upload_audio.sh
```

The last lines of the upload output should show `HTTPS check ... -> 200` for all three files.

## ☐ 6. Create a Login with Amazon (LWA) security profile *(console steps)*

The smart home skill uses LWA for account linking. Amazon offers no API for creating this profile, so you need to click through it once:

1. Open <https://developer.amazon.com/loginwithamazon/console/site/lwa/overview.html>.
2. Click **Create a New Security Profile**.
3. Fill in:
   - **Security Profile Name:** `Halifax Azan`
   - **Security Profile Description:** `Account linking for my private Halifax Azan skill`
   - **Consent Privacy Notice URL:** any https page you own or control, e.g. your GitHub profile. It's only shown to you.
4. Click **Save**.
5. In the list, find the profile and click **Show Client ID and Client Secret** (the gear icon, then **Security Profile**).
6. In your terminal, run the script below and paste the two values when it asks. The secret is hidden while you type, and it goes straight into SSM Parameter Store as a SecureString:

   ```bash
   scripts/store_lwa_secret.sh
   ```

   **Never paste the client secret into a chat, a file or a commit.**

## ☐ 7. Create both Alexa skills

```bash
.venv/bin/python scripts/deploy_skills.py
```

This script:
- creates **Halifax Azan Trigger** (smart home) and **Halifax Azan** (custom, invocation name "halifax azan") in your developer account;
- points both skills at the Lambdas and builds the interaction model (en-CA and en-US);
- enables the custom skill for testing on your account;
- copies the smart home skill's *Alexa Skill Messaging* credentials into SSM as SecureStrings (needed to send events);
- configures LWA account linking;
- redeploys the stack so that **only your two skills** can invoke the Lambdas.

At the end it prints three or more **redirect URLs**, which look like
`https://pitangui.amazon.com/api/skill/link/XXXXXXXX`. You need them in the next step.

## ☐ 8. Allow the redirect URLs *(console step)*

1. Back on <https://developer.amazon.com/loginwithamazon/console/site/lwa/overview.html>, open the **Halifax Azan** profile.
2. Click the gear icon, then **Web Settings**, then **Edit**.
3. Under **Allowed Return URLs**, add **each** redirect URL printed in step 7: `pitangui…`, `layla…` and `alexa.amazon.co.jp…`. Click **Add Another** for each one.
4. Leave **Allowed Origins** empty and click **Save**.

## ☐ 9. Create today's schedules now

The scheduler normally runs at 00:05. Run it once by hand so today's remaining prayers are scheduled:

```bash
scripts/run_scheduler.sh           # creates the remaining prayers for today
scripts/run_scheduler.sh --list    # shows what is waiting to fire
```

## ☐ 10. Link the smart home skill in the Alexa app

1. Open the **Alexa** app on your phone and tap **More**, then **Skills & Games**.
2. Scroll to the bottom, tap **Your Skills**, then the **Dev** tab.
3. Tap **Halifax Azan Trigger**, then **Enable to Use**.
4. Sign in with your Amazon account and tap **Allow**. You should see *"Halifax Azan Trigger has been successfully linked."*
5. Close the page. When prompted, tap **Discover Devices**. If you aren't prompted, go to **Devices**, tap **+**, then **Add Device**, **Other**, then **Discover Devices**.
6. **Azan Trigger** appears as a contact sensor under **Devices**, then **All Devices**.

The **Halifax Azan** custom skill is already enabled for you, because step 7 turned on development testing. Check it from any Echo:

> "Alexa, ask halifax azan to play azan"

## ☐ 11. Create the routines

There are **two sensors**, so Fajr can play on different speakers from the rest of the day:

| Sensor | Opens at | Plays via | Works on |
|---|---|---|---|
| **Azan Trigger** | Dhuhr, Asr, Maghrib, Isha | spoken-reply audio (SSML, at most 240 s) | Echo **and** Sonos/other Alexa-built-in speakers |
| **Fajr Trigger** | Fajr only | stream (AudioPlayer, any length) | **Echo devices** (Alexa built into Sonos can't play skill streams) |

A routine's custom action plays on the one device in **From**, and skill audio can't play on speaker groups. So make **one routine per device per sensor**.

For each device:

1. Alexa app: tap **More**, then **Routines**, then **+**.
2. **Name:** e.g. `Azan Living Room` or `Fajr Bedroom`. Routine names can't contain dashes.
3. **When this happens**, then **Smart Home**, then **Azan Trigger** *or* **Fajr Trigger**, then choose **Opens**.
4. **Add action**, then **Custom**:
   - for Azan Trigger, type `ask halifax azan to play azan`
   - for Fajr Trigger, type `ask halifax azan to play fajr azan`
5. *(Optional)* **Add action**, then **Volume**, set it, and drag it **above** the custom action.
6. **From**: pick the device.
7. **Save**.

Example: Azan Trigger on every speaker in the house, and Fajr Trigger only on the bedroom Echo.

If you add a new sensor or don't see one, say *"Alexa, discover devices."*

## ☐ 12. Test

Tests play a short **iPhone notification ping** (`audio/test.mp3`) on the speakers, not the full adhan:

```bash
.venv/bin/python scripts/test_now.py                  # Azan Trigger routines: every speaker should ping
.venv/bin/python scripts/test_now.py --prayer fajr    # Fajr Trigger routines: Echo Dot should ping
.venv/bin/python scripts/test_now.py --real-azan      # play the real adhan instead
```

The ping overrides the routine's phrase for 2 minutes after a test, so the Fajr routine also pings rather than playing Fajr. If nothing plays, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

---

## Day-to-day

| Task | Command |
|---|---|
| See today's times without creating anything | `scripts/dry_run.sh` |
| What is scheduled right now | `scripts/run_scheduler.sh --list` |
| Re-run today's scheduling (safe to repeat) | `scripts/run_scheduler.sh` |
| Ping every speaker now | `.venv/bin/python scripts/test_now.py` (add `--prayer fajr` or `--real-azan`) |
| Replace a recording | `scripts/convert_audio.sh …` then `scripts/upload_audio.sh` |
| Trigger logs | `sam logs -n TriggerFunction --stack-name halifax-azan --region us-east-1 --tail` |
| Run unit tests | `.venv/bin/python -m pytest -q` |

### Prayer-time settings

The defaults are Halifax, Canada, **method 2 (ISNA)** and **school 0 (standard/Shafi'i Asr)**. These were checked against Ummah Masjid's 2025 timetable: every prayer's start time matched within 0–2 minutes, with no offsets needed. To change them:

```bash
AZAN_METHOD=2 AZAN_SCHOOL=1 scripts/deploy.sh              # e.g. Hanafi Asr
AZAN_TUNE="0,0,0,0,2,0,0,0,0" scripts/deploy.sh            # +2 min on Asr (Imsak,Fajr,Sunrise,Dhuhr,Asr,Maghrib,Sunset,Isha,Midnight)
AZAN_CITY=Dartmouth scripts/deploy.sh
```

Preview first with the same variables, e.g. `AZAN_SCHOOL=1 scripts/dry_run.sh`.

### Time zone and DST

- The daily job runs at **00:05 America/Halifax**. It uses an EventBridge Scheduler cron with a time zone, so it follows AST/ADT automatically.
- Each prayer becomes a one-time `at(YYYY-MM-DDTHH:MM:00)` schedule with `ScheduleExpressionTimezone = America/Halifax`. AWS converts it to UTC for that specific date. The changeover days (2nd Sunday in March, 1st Sunday in November) are covered by unit tests.
- "Today" is always worked out in Halifax time, never UTC.
- Schedules delete themselves after they run (`ActionAfterCompletion = DELETE`).

---

## Costs and risks

Everything is designed to stay inside the AWS **free tier**:

| Service | Usage | Free tier |
|---|---|---|
| Lambda | about 6 invocations a day; Trigger runs about 32 s at 128 MB, roughly 600 GB-s a month | 400,000 GB-s/month, always free |
| EventBridge Scheduler | about 186 invocations a month | 14 million/month free |
| DynamoDB | provisioned 1 RCU / 1 WCU, a few items | 25 RCU/WCU, always free |
| S3 | 2 small MP3s, under 5 MB | 5 GB (first 12 months), then about $0.0001/month |
| CloudFront | a few MB a day | 1 TB and 10 M requests/month, always free |
| SSM Parameter Store | 4 standard SecureStrings | free (standard tier) |
| KMS (`aws/ssm` key) | a few decrypts a day | AWS-managed key, 20,000 requests/month free |
| CloudWatch Logs | small, 14-day retention | 5 GB/month |

**Cost risks to know about:**
1. **The audio URL is public.** Alexa needs a public HTTPS URL, so anyone who learns your CloudFront URL could download the MP3s. At 48 kbps a 3-minute azan is about 1 MB, so it would take about a million downloads in a month to pass the free tier. Set a `BUDGET_EMAIL` (step 4) to be told if that ever happens.
2. **Calling Aladhan with a bad city** makes the scheduler fail. It never loops, so it costs nothing, but there's no azan that day. Check the logs, or run `scripts/dry_run.sh`.
3. **S3 after the first 12 months** costs fractions of a cent.
4. If you ever switch DynamoDB to on-demand, or raise memory or timeouts a lot, check the pricing again.

### Uninstall

```bash
aws s3 rm s3://$(aws cloudformation describe-stacks --stack-name halifax-azan --region us-east-1 --query "Stacks[0].Outputs[?OutputKey=='AudioBucketName'].OutputValue" --output text) --recursive
sam delete --stack-name halifax-azan --region us-east-1
aws ssm delete-parameters --region us-east-1 --names /halifax-azan/lwa/client_id /halifax-azan/lwa/client_secret /halifax-azan/skill/client_id /halifax-azan/skill/client_secret
ask smapi delete-skill -s <smarthome-skill-id>; ask smapi delete-skill -s <custom-skill-id>    # IDs are in .skills.json
```

Then delete the LWA security profile and the routines.
