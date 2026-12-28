# Halifax Azan: complete setup guide

This plays the adhan automatically on your Alexa speakers (Echo, and Sonos or other speakers with Alexa built in) at each prayer time. Fajr can play on different speakers from the other four prayers, for example only in the bedroom.

**Time:** about 1½ hours, once. **Cost:** free (AWS free tier).
**Everything runs in your own accounts.** Your AWS account, your Amazon login and your recordings are never shared with anyone else's copy.

## How it works

```
00:05 every night   Scheduler gets today's times (aladhan.com), sets 5 one-time alarms
At each prayer      Trigger "opens" a virtual contact sensor in your Alexa account:
                      Azan Trigger = Dhuhr, Asr, Maghrib, Isha
                      Fajr Trigger = Fajr
Alexa routine       "When Azan Trigger opens" -> "ask halifax azan to play azan"
Custom skill        replies with your recording from your private CloudFront URL
```

## What you need

- [ ] A **Mac** (Linux works too, with your package manager instead of Homebrew)
- [ ] Your **Amazon account**: the one your Echo or Sonos speakers are registered to
- [ ] An **AWS account** (free to create; needs a credit card for identity, but this setup stays in the free tier)
- [ ] **Three recordings** you're allowed to use: one for Fajr, two that alternate for the other prayers. MP3, M4A or WAV, from your own source. Non-Fajr recordings must be **4 minutes or shorter**.
- [ ] The **Alexa app** on your phone

> **Golden rule:** use the **same Amazon login** for the developer account (step 2) as your speakers use. The skills stay private "development" skills, which only work on the account that created them.

## Before you start: Terminal basics

Most steps are commands you paste into **Terminal**, the Mac's command-line app. You don't need to understand them, just copy them exactly.

1. **Open Terminal:** press **⌘ + Space**, type `Terminal`, press **Return**. A window with a blinking cursor opens.
2. **Run a command:** copy one gray command box from this guide, paste it into Terminal (**⌘ + V**) and press **Return**. Wait until the prompt (the line ending in `%`) comes back before pasting the next one.
3. **When a command asks a question,** type the answer and press **Return**. When it asks for a **password**, nothing appears as you type; that's normal. (Your Mac login password is used for installing tools only.)
4. **Install Homebrew** (the installer the guide uses for other tools). Paste this, press Return, and follow what it prints:

   ```bash
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```

   At the end it shows **"Next steps"** with two or three commands starting with `echo` and `eval`. **Copy and run those too**, otherwise `brew` won't be found. Then close Terminal and open a new window.

> ✅ **It worked if** `brew --version` prints a version number, like `Homebrew 4.x.x`.

5. **If something goes wrong,** read the last few lines it printed (they usually say what's missing), then check [TROUBLESHOOTING.md](TROUBLESHOOTING.md). Running a step again is safe; every script in this guide can be re-run.

---

# Part A: Accounts

## ☐ 1. AWS account and command-line access

1. Create an account at <https://aws.amazon.com> (click **Create an AWS Account**), if you don't have one.
2. Sign in to the console, open **IAM → Users → Create user**.
   - Name: `azan-admin`. Don't tick console access.
   - Permissions: **Attach policies directly → AdministratorAccess** (needed to create the stack; you can tighten it later).
3. Open the new user → **Security credentials → Create access key → Command Line Interface (CLI)**. Keep the window open for step 3.

> ✅ **It worked if** you see an **Access key** and a **Secret access key** on screen. Don't close this page until step 3 is done; the secret is only shown once.

> **Never share an access key**: not in chat, email, screenshots or code. If it's ever exposed, delete it in IAM and create a new one.

## ☐ 2. Amazon developer account

1. Go to <https://developer.amazon.com> and click **Sign in**.
2. Use the **same Amazon login as your speakers**.
3. If asked, complete the developer profile and accept the terms. It's free.

> ✅ **It worked if** you land on the **Amazon Developer** dashboard and your name is in the top-right corner.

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

> ✅ **It worked if** it prints three lines: `UserId`, `Account` (a 12-digit number) and `Arn` ending in `user/azan-admin`. Also check the other tools: `sam --version`, `ask --version` and `ffmpeg -version` each print a version.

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

> ✅ **It worked if** the last line says something like `99 passed` with **no** `failed`. Every later command assumes Terminal is in this folder; if you open a new window, run `cd ~/Codes/halifax-azan` first.

## ☐ 5. Sign the ASK CLI in to your developer account

```bash
ask configure
```

- Profile name: press Enter for `default`.
- A browser opens: sign in with your **developer account** (step 2) and click **Allow**.
- **"Do you want to link your AWS account in order to host your Alexa skills?"** → **No**.

> ✅ **It worked if** the browser says you can close the window, and Terminal prints a message that the profile was set up / initialized successfully.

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

> ✅ **It worked if** `scripts/dry_run.sh` prints a heading with **your city**, then a table with Fajr, Dhuhr, Asr, Maghrib and Isha, each with a local time that matches your masjid within a couple of minutes.

## ☐ 7. Deploy to AWS

```bash
scripts/deploy.sh
```

It takes 3–5 minutes (the first run can take up to 10, mostly CloudFront) and creates everything in **us-east-1**: 4 Lambdas, a DynamoDB table, a private S3 bucket behind CloudFront, the nightly 00:05 schedule and IAM roles.

Recommended: uncomment `BUDGET_EMAIL` (and optionally `BUDGET_LIMIT`, default $3) in `config.env` and deploy again, to get an email if your AWS bill heads over that amount in a month.

> ✅ **It worked if** the last lines include `Successfully created/updated stack - halifax-azan in us-east-1`. (The budget alert needs no confirmation. Note it covers your **whole AWS account**, so other things you run there, like a Route 53 domain at $0.50/month, count toward the limit. Set `BUDGET_LIMIT` a little above your normal monthly bill.)

## ☐ 8. Add your recordings

```bash
scripts/convert_audio.sh "/path/to/your fajr adhan.mp3" fajr     # Fajr only
scripts/convert_audio.sh "/path/to/adhan one.mp3"       azan1    # these two alternate day by day
scripts/convert_audio.sh "/path/to/adhan two.mp3"       azan2    #   for Dhuhr, Asr, Maghrib, Isha
scripts/upload_audio.sh
```

The upload ends with `HTTPS check ... -> 200` for every file. A short test beep (`test.mp3`) is created automatically; to use your own test sound, run `scripts/convert_audio.sh <file> test` before uploading.

- **All three recordings must be under 240 seconds** (Alexa's limit for the playback method that works reliably on every speaker, Echo and Sonos alike). Each convert prints the length and warns if it's too long. **To make one fit,** add a third word:
  - `fit` (best for an adhan): shortens only the long pauses between phrases to 1.8 seconds, so **every word is kept**. A 253-second Fajr adhan comes out at 236 seconds.

    ```bash
    scripts/convert_audio.sh "/path/to/your fajr adhan.mp3" fajr fit
    ```
  - a number, e.g. `235`: cuts the end at that many seconds with a 4-second fade-out. Only use this if `fit` isn't enough, since it drops the last phrases.

  Listen to the result (`open audio/fajr.mp3`) before uploading.
- **Tip for file paths:** instead of typing a path, drag the file from Finder into the Terminal window; it pastes the full path. Keep the quotes around paths with spaces.
- The repo already includes converted recordings (`audio/fajr.mp3`, `azan1.mp3`, `azan2.mp3`), so you can skip the convert commands and just run `scripts/upload_audio.sh`. Converting your own replaces them. Only use recordings you have the right to use.

> ✅ **It worked if** each convert prints `Wrote ... (NNNs)` with no warning, and the upload ends with `HTTPS check fajr.mp3 -> 200`, `azan1.mp3 -> 200`, `azan2.mp3 -> 200` and `test.mp3 -> 200`.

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

> ✅ **It worked if** the script prints `Stored /halifax-azan/lwa/client_id and /halifax-azan/lwa/client_secret (SecureString).`

## ☐ 10. Create both skills

```bash
.venv/bin/python scripts/deploy_skills.py
```

This creates **Halifax Azan Trigger** (smart home: the virtual sensors) and **Halifax Azan** (custom skill, invocation name "halifax azan") in your developer account, connects them to your Lambdas, sets up account linking and locks the Lambdas to your two skills. It takes a few minutes.

At the end it prints **redirect URLs**, like `https://pitangui.amazon.com/api/skill/link/XXXXXXXX`. Keep them for the next step.

> ✅ **It worked if** it prints `Account linking configured`, a list of 3 URLs, then `Done.` with two skill IDs (`amzn1.ask.skill...`). If it says `SKIPPED account linking`, step 9's script didn't run; do it and re-run this step. Both skills also now appear at <https://developer.amazon.com/alexa/console/ask>.

## ☐ 11. Allow the redirect URLs

1. Back on the Login with Amazon page, open the **Halifax Azan** profile → gear icon → **Web Settings** → **Edit**.
2. Under **Allowed Return URLs**, add **every** URL from step 10 (`pitangui…`, `layla…`, `alexa.amazon.co.jp…`), clicking **Add Another** between them.
3. Leave Allowed Origins empty. **Save**.

> ✅ **It worked if** the Web Settings page shows all 3 URLs under **Allowed Return URLs**.

## ☐ 12. Link the skill in the Alexa app

1. Alexa app → **More → Skills & Games** → scroll down → **Your Skills** → **Dev** tab.
   You'll see two skills. **Halifax Azan** is already enabled. **Halifax Azan Trigger** says "account linking required"; that's the one to tap.
2. Tap **Halifax Azan Trigger → Enable to Use**, sign in, tap **Allow**. You should see *"successfully linked"*.
3. Tap **Discover Devices** (or say *"Alexa, discover devices"*).
4. Under **Devices → All Devices** you should now have **Azan Trigger** and **Fajr Trigger** (contact sensors).

   Only one showing? Run `scripts/sync_devices.sh`, fully close the Alexa app (swipe it away), and reopen it.

5. Check the custom skill by voice on any speaker: *"Alexa, ask halifax azan to play azan"*. Say *"Alexa, stop"* to end it.

> ✅ **It worked if** both sensors are listed under **Devices → All Devices**, and the speaker starts playing an adhan when you ask it.

---

# Part E: Routines (which speaker plays what)

## ☐ 13. Plan your routines

A routine plays on **one** speaker (its "Hear Alexa from" device), so you make **one routine per speaker per sensor**:

| Sensor | Prayers | Phrase in the routine | Speakers it works on |
|---|---|---|---|
| **Azan Trigger** | Dhuhr, Asr, Maghrib, Isha | `ask halifax azan to play azan` | Echo **and** Sonos / other Alexa-built-in speakers |
| **Fajr Trigger** | Fajr | `ask halifax azan to play fajr azan` | Echo **and** Sonos / other Alexa-built-in speakers |

**You choose which prayers each speaker plays** by which routines you give it:

| Give a speaker… | and it plays |
|---|---|
| an **Azan** routine only | Dhuhr, Asr, Maghrib, Isha (no Fajr) |
| a **Fajr** routine only | **Fajr only** (e.g. a bedroom Echo, so nobody is woken elsewhere) |
| both routines | all five prayers |

Write your list before you start. **Example: Fajr only on the bedroom Echo Dot, every other prayer on the Sonos speakers** (this is the setup this project was built for):

| Routine name | When | Hear Alexa from |
|---|---|---|
| Azan Sonos Arc | Azan Trigger opens | Sonos Arc (living room) |
| Azan Hall Era 1 | Azan Trigger opens | Hall Era 300 |
| Azan Hall Era 2 | Azan Trigger opens | 2nd hall Era 300 |
| Azan Bedroom Era | Azan Trigger opens | Bedroom Era 300 |
| Fajr Echo Dot | **Fajr Trigger** opens | Echo Dot (bedroom) |

The Echo Dot has **no** Azan routine, so it stays quiet for Dhuhr–Isha; the Sonos speakers have no Fajr routine, so only the Echo Dot plays Fajr. That's 5 routines in total.

In the Alexa app, pick the **Alexa** entry for each speaker under **Hear Alexa from** (the speaker-with-waves icon, e.g. "Era 300 Bedroom"), not the Sonos skill's music entry with the box-speaker icon (e.g. "Bedroom Sonos").

- **Routine names can't contain dashes.**
- **Stereo pairs** (e.g. two Sonos as a pair) count as one speaker: make one routine for the pair.
- Speaker **groups** don't work for skill audio; use one routine per speaker.

## ☐ 14. Create each routine

In the Alexa app: **More → Routines → +**

1. **Name:** e.g. `Azan Sonos Arc`.
2. **When:** **Add an event → Smart Home → Azan Trigger** (or **Fajr Trigger**) **→ Opens**.
3. **Alexa will:**
   - **Add action → Volume** → choose a level (start around 6–8; a TV soundbar may need more).
   - **Add action → Custom** → type the phrase from the table exactly, e.g. `ask halifax azan to play azan`.
   - Make sure **Volume is above the Custom action** (drag the ☰ handle), so the volume is set before playback.
4. **Hear Alexa from:** pick the one speaker.
5. **Save / Finish**.

**Check every speaker you used, once** (Alexa app → **Devices** → the speaker → ⚙ **Device Settings**):
- **No red "Device offline" banner.** If there is one, unplug that speaker for 10 seconds and reopen the page. Sonos speakers (especially soundbars like the Arc) sometimes show offline while still answering voice, and then silently ignore routines.
- **Do Not Disturb: Off, with no schedule** that covers a prayer time. A night-time DND schedule on a bedroom Echo silently skips **Fajr**.

**Shortcut:** after making the first one, you can ask Alexa+ in the app: *Copy my routine "Azan Sonos Arc". Name the copy "Azan Hall Era 1" and change "Hear Alexa from" to Ahmed's Sonos Era 300. Keep the trigger, actions and volume the same.* Then open each copy and check the **When** and **Hear Alexa from** lines, because copies sometimes keep the old values.

> ✅ **It worked if** **More → Routines** lists every routine from your plan, each with its switch **on**, and opening each one shows the right sensor under **When** and the right speaker under **Hear Alexa from**.

## ☐ 15. Schedule today

The nightly job runs at 00:05; run it once now so today's remaining prayers are scheduled:

```bash
scripts/run_scheduler.sh
scripts/run_scheduler.sh --list
```

> ✅ **It worked if** `--list` shows rows like `azan-20270115-asr | ENABLED`, one for each prayer **still to come today**. Late at night the list can be empty; that's fine, tomorrow's are created at 00:05.

---

# Part F: Test

Tests play a **short beep/ping**, not the full adhan.

## ☐ 16. Test every routine at once

```bash
.venv/bin/python scripts/test_now.py                 # Azan Trigger: every Azan routine should ping
.venv/bin/python scripts/test_now.py --prayer fajr   # Fajr Trigger: only your Fajr speaker(s)
```

If a speaker on the Fajr list pings at the first test, or nothing pings at the second, that routine's **When** is on the wrong sensor.

> ✅ **It worked if** Terminal prints `OK: {...}` and, within about 5 seconds, every Azan speaker plays the ping. The Fajr test pings **only** your Fajr speakers.

## ☐ 17. Test one speaker at a time

```bash
scripts/test_window.sh          # for 10 minutes, every routine plays the ping
```

Then in the Alexa app open each routine and tap **▶ (play)**. Only its speaker should ping. End early with `scripts/test_window.sh off`.

> ✅ **It worked if** the script prints `{"test_mode_minutes": 10, ...}`, and each routine you play pings on exactly its own speaker. A speaker that never pings (but answers *"Alexa, ask halifax azan to play azan"* by voice) is almost always marked **offline** or has **Do Not Disturb** on: see the speaker check in step 14, or TROUBLESHOOTING.md section 3.

To hear the real adhan instead: `.venv/bin/python scripts/test_now.py --real-azan` (say *"Alexa, stop"* to end it).

# Part G: The phone app

## ☐ 18. Put the app on your phone

A private web app on your own AWS account, so there's no App Store and no Apple developer fee. `scripts/deploy.sh` already created everything it needs.

1. Publish it. This prints the app's address (`https://….cloudfront.net`):

    ```bash
    scripts/upload_app.sh
    ```

2. Choose its passcode (at least 8 characters; typing is hidden and only a salted hash is stored):

    ```bash
    scripts/set_app_passcode.sh
    ```

3. On the iPhone, open the address in **Safari**, tap **Share** → **Add to Home Screen** → **Add**. (Android: Chrome → **⋮** → **Add to Home screen**.)
4. Open **Azan** from the Home Screen and sign in. It stays signed in for 180 days.
5. Under **Speakers**, tap **Name it** for each one. Speakers appear after they have been sent an adhan or a ping. To find out which is which, tap **▶** on one routine in the Alexa app while **Test mode** is on, then see which speaker the app lists.

> ✅ **It worked if** the app shows today's five times and a countdown, and **Ping daytime speakers** plays the ping on every Azan speaker.

Good to know:

- Switching a prayer off is **every day until you switch it back on**. Pings still work. If the setting can't be read at prayer time, the adhan plays.
- "Sent to" means the speaker asked for the recording and got it. Alexa doesn't report whether it was audible.
- Forgot the passcode, or lost the phone? Run `scripts/set_app_passcode.sh` again: it signs every phone out within a minute or so. Ten wrong passcodes lock sign-in for 15 minutes.

## ☐ 19. Set up the Stop button

While an azan is playing, the app shows a large **Stop the azan** button. Amazon gives no direct way to cancel audio that is already playing, so the button opens a third sensor, **Azan Stop**, and a routine on each speaker does the stopping. **Without these routines the button can't stop a speaker that is already playing.**

1. If **Azan Stop** isn't in the Alexa app under **Devices**, run `scripts/sync_devices.sh` and reopen the app.
2. **Try one routine for every speaker first:**
    - **Name:** `Stop Azan`
    - **When:** Smart Home → **Azan Stop** → **Opens**
    - **Alexa will:** **Device Settings → Stop Audio** → **All Devices** (if it asks)
3. Play the real azan with `.venv/bin/python scripts/test_now.py --real-azan`, open the phone app and tap **Stop the azan**. Note which speakers go quiet.
4. **For any speaker that keeps playing** (some people report that Stop Audio doesn't work on Sonos), add a routine of its own:
    - **When:** **Azan Stop** → **Opens**
    - **Alexa will:** **Custom** → `ask halifax azan to stop`
    - **Hear Alexa from:** that speaker. A Custom action runs on one speaker only, so make one routine per speaker.

> ✅ **It worked if** every speaker goes quiet within a few seconds of tapping the button. If one ignores both, use **Volume → 0** for it instead. Its azan routine must then set its own volume first (step 14), or the next azan will be silent. Test the Fajr speaker too: `.venv/bin/python scripts/test_now.py --prayer fajr --real-azan`.

Stop affects only the azan playing now; the next prayer plays as usual. If you tap it before a speaker has started, that speaker stays silent.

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
| Stop the azan that's playing | the phone app (step 19), or say *"Alexa, stop"* |
| Switch a prayer off, ping, or see what played | the phone app (step 18) |
| Change the app passcode (signs every phone out) | `scripts/set_app_passcode.sh` |
| Publish changes to the app's screens | `scripts/upload_app.sh` |
| Preview the app on this Mac with sample data | `.venv/bin/python scripts/preview_app.py` |
| Change city/method/offsets | edit `config.env`, check with `scripts/dry_run.sh`, then `scripts/deploy.sh` |
| Replace a recording | `scripts/convert_audio.sh <file> azan1` then `scripts/upload_audio.sh` |
| Get updates from GitHub | `git pull && scripts/deploy.sh` |
| Sensor missing in the Alexa app | `scripts/sync_devices.sh`, then reopen the app |
| Trigger logs | `sam logs -n TriggerFunction --stack-name halifax-azan --region us-east-1 --tail` |

## Known limits

- **Only your account:** the skills are private development skills. Speakers on another Amazon account need their own copy of this setup.
- **240-second limit:** every recording plays as a spoken-reply audio clip (the only method that plays reliably from routines on all speakers), so each must be under 240 s. Use `scripts/convert_audio.sh <file> <name> fit`.
- **Sonos speakers and soundbars** (e.g. the Arc) can drop offline in the Alexa app and then ignore routines while still answering voice. Unplugging them for 10 seconds fixes it; see TROUBLESHOOTING.md section 3.
- **Do Not Disturb** silences routines. Keep DND schedules off on speakers that play Fajr.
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
| DynamoDB | two tables, 3 RCU / 2 WCU in total, a few items | 25 RCU/WCU, always free |
| S3 | 2 small MP3s, under 5 MB | 5 GB (first 12 months), then about $0.0001/month |
| CloudFront | a few MB a day | 1 TB and 10 M requests/month, always free |
| SSM Parameter Store | 5 standard SecureStrings | free (standard tier) |
| KMS (`aws/ssm` key) | a few decrypts a day | AWS-managed key, 20,000 requests/month free |
| Phone app | a few hundred small requests a day while it's open | inside the Lambda and CloudFront limits above |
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
