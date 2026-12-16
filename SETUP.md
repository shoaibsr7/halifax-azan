# Halifax Azan: complete setup guide

This plays the adhan automatically on your Alexa speakers (Echo, and Sonos or other speakers with Alexa built in) at each prayer time. Fajr can play on different speakers from the other four prayers, for example only in the bedroom.

**Time:** about 1½ hours, once. **Cost:** free (AWS free tier).
**Everything runs in your own accounts.** Your AWS account, your Amazon login and your recordings are never shared with anyone else's copy.

## How it works

```
00:05 every night     Scheduler looks up today's times (aladhan.com) and sets 5 one-time alarms
At each prayer        Trigger "opens" a virtual contact sensor in your Alexa account
                        Azan Trigger: Dhuhr, Asr, Maghrib, Isha
                        Fajr Trigger: Fajr
Alexa routine         "When Azan Trigger opens" -> "ask halifax azan to play azan" on a speaker
Custom skill          answers with your recording, served from your private CloudFront URL
```

## What you need

- [ ] A **Mac** (Linux works too, with your package manager instead of Homebrew)
- [ ] Your **Amazon account**: the one your Echo or Sonos speakers are registered to
- [ ] An **AWS account** (free to create; needs a credit card for identity, but this setup stays in the free tier)
- [ ] **Three recordings** you're allowed to use: one for Fajr, two that alternate for the other prayers. MP3, M4A or WAV, from your own source. Non-Fajr recordings must be **4 minutes or shorter**.
- [ ] The **Alexa app** on your phone

> **Golden rule:** use the **same Amazon login** for the developer account (step 2) as your speakers use. The skills stay private "development" skills, which only work on the account that created them.

---

# Part A: Accounts

## ☐ 1. AWS account and command-line access

1. Create an account at <https://aws.amazon.com> (click **Create an AWS Account**), if you don't have one.
2. Sign in to the console, open **IAM → Users → Create user**.
   - Name: `azan-admin`. Don't tick console access.
   - Permissions: **Attach policies directly → AdministratorAccess** (needed to create the stack; you can tighten it later).
3. Open the new user → **Security credentials → Create access key → Command Line Interface (CLI)**. Keep the window open for step 3.

> **Never share an access key**: not in chat, email, screenshots or code. If it's ever exposed, delete it in IAM and create a new one.

## ☐ 2. Amazon developer account

1. Go to <https://developer.amazon.com> and click **Sign in**.
2. Use the **same Amazon login as your speakers**.
3. If asked, complete the developer profile and accept the terms. It's free.

---

# Part B: Tools and code

## ☐ 3. Install the tools

You need the AWS CLI, SAM CLI, ffmpeg, Python 3.12, Node.js and the ASK CLI. With [Homebrew](https://brew.sh):

```bash
brew install awscli aws-sam-cli ffmpeg python@3.12 node git
npm install -g --prefix ~/.npm-global ask-cli
echo 'export PATH="$HOME/.npm-global/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
```

Connect the AWS CLI to the key from step 1:

```bash
aws configure
```

Paste the **Access key ID** and **Secret access key** when asked (in your own terminal only). Region: `us-east-1`. Output: `json`. Check it:

```bash
aws sts get-caller-identity
```

## ☐ 4. Get the code

Accept the GitHub invite (from your email or <https://github.com/notifications>), then:

```bash
mkdir -p ~/Codes && cd ~/Codes
git clone https://github.com/shoaibsr7/halifax-azan.git
cd halifax-azan
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

The tests should all pass. **Every command below is run from this `halifax-azan` folder.**

## ☐ 5. Sign the ASK CLI in to your developer account

```bash
ask configure
```

- Profile name: press Enter for `default`.
- A browser opens: sign in with your **developer account** (step 2) and click **Allow**.
- **"Do you want to link your AWS account in order to host your Alexa skills?"** → **No**.

---

# Part C: Your prayer times and the AWS stack

## ☐ 6. Choose your city and check the times

```bash
cp config.env.example config.env
open -e config.env
```

Set `AZAN_CITY`, `AZAN_COUNTRY` and `AZAN_TIMEZONE` (an [IANA name](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones) like `America/Toronto`). Save, then preview today's times:

```bash
scripts/dry_run.sh
```

**Compare them with your masjid's timetable.** If they differ:
- Try another `AZAN_METHOD` ([list](https://aladhan.com/calculation-methods)); 2 = ISNA is common in North America.
- Hanafi Asr: `AZAN_SCHOOL=1`.
- Shift single prayers with `AZAN_TUNE` (minutes, in the order Imsak, Fajr, Sunrise, Dhuhr, Asr, Maghrib, Sunset, Isha, Midnight). E.g. `0,0,0,0,2,0,0,0,0` adds 2 min to Asr.

Re-run `scripts/dry_run.sh` until it matches. Also check a DST day, e.g. `scripts/dry_run.sh --date 2027-03-14`.

`config.env` is private to your computer (not in git) and is used by every deploy.

## ☐ 7. Deploy to AWS

```bash
scripts/deploy.sh
```

It takes 3–5 minutes (the first run can take up to 10, mostly CloudFront) and creates everything in **us-east-1**: 4 Lambdas, a DynamoDB table, a private S3 bucket behind CloudFront, the nightly 00:05 schedule and IAM roles.

Recommended: uncomment `BUDGET_EMAIL` in `config.env` and deploy again, to get an email if AWS ever charges more than $1 in a month.

## ☐ 8. Add your recordings

```bash
scripts/convert_audio.sh "/path/to/your fajr adhan.mp3" fajr     # Fajr only
scripts/convert_audio.sh "/path/to/adhan one.mp3"       azan1    # these two alternate day by day
scripts/convert_audio.sh "/path/to/adhan two.mp3"       azan2    #   for Dhuhr, Asr, Maghrib, Isha
scripts/upload_audio.sh
```

The upload ends with `HTTPS check ... -> 200` for every file. A short test beep (`test.mp3`) is created automatically; to use your own test sound, run `scripts/convert_audio.sh <file> test` before uploading.

- `azan1` and `azan2` must be **under 240 seconds** (Alexa's limit for the playback method that also works on Sonos). Trim longer ones first.
- `fajr` can be any length, but it only plays on **Echo** devices (see step 13).
- Only use recordings you have the right to use. They're never committed to git.

---

# Part D: The Alexa skills

## ☐ 9. Create a Login with Amazon security profile

Account linking needs this, and Amazon has no API for it, so it's a few clicks:

1. Open <https://developer.amazon.com/loginwithamazon/console/site/lwa/overview.html> (signed in as in step 2).
2. **Create a New Security Profile**:
   - Name: `Halifax Azan`
   - Description: `Account linking for my private azan skill`
   - Consent Privacy Notice URL: any https page you control, e.g. your GitHub profile (only you will see it)
3. **Save**. Then on the profile, click the gear icon → **Security Profile** → **Show Client ID and Client Secret**.
4. In your terminal, run this and paste the two values when asked (the secret is hidden as you type and is stored encrypted in AWS SSM):

   ```bash
   scripts/store_lwa_secret.sh
   ```

> **Never paste the client secret anywhere else** (chat, screenshot, file). If it leaks, create a new security profile and run the script again.

## ☐ 10. Create both skills

```bash
.venv/bin/python scripts/deploy_skills.py
```

This creates **Halifax Azan Trigger** (smart home: the virtual sensors) and **Halifax Azan** (custom skill, invocation name "halifax azan") in your developer account, connects them to your Lambdas, sets up account linking and locks the Lambdas to your two skills. It takes a few minutes.

At the end it prints **redirect URLs**, like `https://pitangui.amazon.com/api/skill/link/XXXXXXXX`. Keep them for the next step.

## ☐ 11. Allow the redirect URLs

1. Back on the Login with Amazon page, open the **Halifax Azan** profile → gear icon → **Web Settings** → **Edit**.
2. Under **Allowed Return URLs**, add **every** URL from step 10 (`pitangui…`, `layla…`, `alexa.amazon.co.jp…`), clicking **Add Another** between them.
3. Leave Allowed Origins empty. **Save**.

## ☐ 12. Link the skill in the Alexa app

1. Alexa app → **More → Skills & Games** → scroll down → **Your Skills** → **Dev** tab.
   You'll see two skills. **Halifax Azan** is already enabled. **Halifax Azan Trigger** says "account linking required"; that's the one to tap.
2. Tap **Halifax Azan Trigger → Enable to Use**, sign in, tap **Allow**. You should see *"successfully linked"*.
3. Tap **Discover Devices** (or say *"Alexa, discover devices"*).
4. Under **Devices → All Devices** you should now have **Azan Trigger** and **Fajr Trigger** (contact sensors).

   Only one showing? Run `scripts/sync_devices.sh`, fully close the Alexa app (swipe it away), and reopen it.
5. Check the custom skill by voice on any speaker: *"Alexa, ask halifax azan to play azan"*. Say *"Alexa, stop"* to end it.

---

# Part E: Routines (which speaker plays what)

## ☐ 13. Plan your routines

A routine plays on **one** speaker (its "Hear Alexa from" device), so you make **one routine per speaker per sensor**:

| Sensor | Prayers | Phrase in the routine | Speakers it works on |
|---|---|---|---|
| **Azan Trigger** | Dhuhr, Asr, Maghrib, Isha | `ask halifax azan to play azan` | Echo **and** Sonos / other Alexa-built-in speakers |
| **Fajr Trigger** | Fajr | `ask halifax azan to play fajr azan` | **Echo devices only** (Sonos can't play the long Fajr stream) |

Write your list before you start. Example for a house with 3 speakers:

| Routine name | When | Hear Alexa from |
|---|---|---|
| Azan Kitchen Echo | Azan Trigger opens | Kitchen Echo |
| Azan Living Sonos | Azan Trigger opens | Living Room Sonos |
| Azan Bedroom Echo | Azan Trigger opens | Bedroom Echo |
| Fajr Bedroom Echo | **Fajr Trigger** opens | Bedroom Echo |

- **Routine names can't contain dashes.**
- **Stereo pairs** (e.g. two Sonos as a pair) count as one speaker: make one routine for the pair.
- Speaker **groups** don't work for skill audio; use one routine per speaker.

## ☐ 14. Create each routine

In the Alexa app: **More → Routines → +**

1. **Name:** e.g. `Azan Kitchen Echo`.
2. **When:** **Add an event → Smart Home → Azan Trigger** (or **Fajr Trigger**) **→ Opens**.
3. **Alexa will:**
   - **Add action → Volume** → choose a level (start around 6–8; a TV soundbar may need more).
   - **Add action → Custom** → type the phrase from the table exactly, e.g. `ask halifax azan to play azan`.
   - Make sure **Volume is above the Custom action** (drag the ☰ handle), so the volume is set before playback.
4. **Hear Alexa from:** pick the one speaker.
5. **Save / Finish**.

**Shortcut:** after making the first one, you can ask Alexa+ in the app: *Copy my routine "Azan Kitchen Echo". Name the copy "Azan Living Sonos" and change "Hear Alexa from" to Living Room Sonos. Keep the trigger, actions and volume the same.* Then open each copy and check the **When** and **Hear Alexa from** lines, because copies sometimes keep the old values.

## ☐ 15. Schedule today

The nightly job runs at 00:05; run it once now so today's remaining prayers are scheduled:

```bash
scripts/run_scheduler.sh
scripts/run_scheduler.sh --list
```

---

# Part F: Test

Tests play a **short beep/ping**, not the full adhan.

## ☐ 16. Test every routine at once

```bash
.venv/bin/python scripts/test_now.py                 # Azan Trigger: every Azan routine should ping
.venv/bin/python scripts/test_now.py --prayer fajr   # Fajr Trigger: only your Fajr speaker(s)
```

If a speaker on the Fajr list pings at the first test, or nothing pings at the second, that routine's **When** is on the wrong sensor.

## ☐ 17. Test one speaker at a time

```bash
scripts/test_window.sh          # for 10 minutes, every routine plays the ping
```

Then in the Alexa app open each routine and tap **▶ (play)**. Only its speaker should ping. End early with `scripts/test_window.sh off`.

To hear the real adhan instead: `.venv/bin/python scripts/test_now.py --real-azan` (say *"Alexa, stop"* to end it).

**You're done.** From now on it runs by itself every day. If something doesn't play, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

---

## Day-to-day

| Task | Command |
|---|---|
| See today's times without changing anything | `scripts/dry_run.sh` |
| What's scheduled right now | `scripts/run_scheduler.sh --list` |
| Re-create today's schedules (safe to repeat) | `scripts/run_scheduler.sh` |
| Ping every speaker | `.venv/bin/python scripts/test_now.py` (add `--prayer fajr` or `--real-azan`) |
| Test speakers one by one | `scripts/test_window.sh` |
| Change city/method/offsets | edit `config.env`, check with `scripts/dry_run.sh`, then `scripts/deploy.sh` |
| Replace a recording | `scripts/convert_audio.sh <file> azan1` then `scripts/upload_audio.sh` |
| Get updates from GitHub | `git pull && scripts/deploy.sh` |
| Sensor missing in the Alexa app | `scripts/sync_devices.sh`, then reopen the app |
| Trigger logs | `sam logs -n TriggerFunction --stack-name halifax-azan --region us-east-1 --tail` |

## Known limits

- **Only your account:** the skills are private development skills. Speakers on another Amazon account need their own copy of this setup.
- **Sonos / Alexa-built-in speakers** can't play skill streams, so they get the adhan as a spoken-reply clip (max 240 s) and can't play Fajr if your Fajr recording is longer.
- **TV soundbars** (e.g. Sonos Arc) in standby can stay silent; see TROUBLESHOOTING.md.
- **No internet or AWS outage at 00:05** means no adhan that day; run `scripts/run_scheduler.sh` by hand.

### Time zone and DST

- The daily job runs at **00:05 in your time zone**. It uses an EventBridge Scheduler cron with a time zone, so it follows AST/ADT automatically.
- Each prayer becomes a one-time `at(YYYY-MM-DDTHH:MM:00)` schedule with `ScheduleExpressionTimezone = <your time zone>`. AWS converts it to UTC for that specific date. The changeover days (2nd Sunday in March, 1st Sunday in November) are covered by unit tests.
- "Today" is always worked out in your local time, never UTC.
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
1. **The audio URL is public.** Alexa needs a public HTTPS URL, so anyone who learns your CloudFront URL could download the MP3s. At 48 kbps a 3-minute azan is about 1 MB, so it would take about a million downloads in a month to pass the free tier. Set a `BUDGET_EMAIL` (step 6) to be told if that ever happens.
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
