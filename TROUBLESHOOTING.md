# Troubleshooting

Start by finding out *which half* is failing. Run:

```bash
.venv/bin/python scripts/test_now.py
```

- **The script prints `FAILED`:** the AWS side or the tokens are the problem. Read the log tail it prints.
- **The script prints `OK` but nothing plays:** the Alexa side is the problem (the routine, the custom skill or the audio).

Useful logs (all in us-east-1):

```bash
sam logs -n TriggerFunction    --stack-name halifax-azan --region us-east-1 --start-time '30min ago'
sam logs -n SmartHomeFunction  --stack-name halifax-azan --region us-east-1 --start-time '1h ago'
sam logs -n AzanSkillFunction  --stack-name halifax-azan --region us-east-1 --start-time '30min ago'
sam logs -n SchedulerFunction  --stack-name halifax-azan --region us-east-1 --start-time '1d ago'
```

---

## 1. "Azan Trigger" does not appear in the Alexa app

| Check | How |
|---|---|
| The skill is enabled and linked | Alexa app: **More**, then **Skills & Games**, then **Your Skills**, then **Dev**. **Halifax Azan Trigger** should say *Enabled*. If not, see section 2. |
| Discovery ran | **Devices**, then **+**, then **Add Device**, then **Other**, then **Discover Devices**. You can also say *"Alexa, discover devices."* |
| Discovery reached your Lambda | `sam logs -n SmartHomeFunction …` should show `Directive: {"directive": {"header": {"namespace": "Alexa.Discovery"…` and `Response: Discover.Response`. |
| No log at all | The skill endpoint or permission is wrong. Re-run `.venv/bin/python scripts/deploy_skills.py`. The smart home Lambda must be in **us-east-1**, and the skill's locale must match your Alexa app's language (en-CA or en-US are both included). |
| `AccessDenied` / no invocation after deploy_skills | The Lambda permission is locked to the skill ID in `.skills.json`. If you deleted and recreated the skill, delete `.skills.json` and re-run `deploy_skills.py`. |
| Wrong Amazon account | The developer account and the Alexa app must use the **same** login. |

Device discovered but the routine trigger is missing? Close and reopen the Alexa app, then look under **When this happens**, then **Smart Home**, then **Azan Trigger**, and pick the **Opens** trigger.

**Fajr Trigger (or another new sensor) is missing but Azan Trigger is there:** run `scripts/sync_devices.sh`, then fully close and reopen the Alexa app.

## 2. Account linking fails

The symptom is *"Unable to link Halifax Azan Trigger at this time"*, or a Login with Amazon error page.

1. **Redirect URLs.** The security profile's **Web Settings**, then **Allowed Return URLs**, must contain all three of these, with no trailing spaces. `<vendorId>` is in `.skills.json`:
   ```
   https://pitangui.amazon.com/api/skill/link/<vendorId>
   https://layla.amazon.com/api/skill/link/<vendorId>
   https://alexa.amazon.co.jp/api/skill/link/<vendorId>
   ```
2. **Wrong client ID or secret.** Re-run `scripts/store_lwa_secret.sh` with the values from the LWA console (**Show Client ID and Client Secret**), then `.venv/bin/python scripts/deploy_skills.py`.
3. **The page logs in but then fails at "AcceptGrant".** Linking itself worked, but swapping the grant code for tokens failed. Check:
   - `sam logs -n SmartHomeFunction`. Look for `AcceptGrant failed: …`.
   - `invalid_client`: the **skill messaging** credentials in SSM (`/halifax-azan/skill/*`) are wrong or missing. Re-running `deploy_skills.py` copies them again.
   - `Missing SSM parameters`: same fix.
   - These are *different* from the LWA profile's client ID and secret. The skill messaging ones are on the developer console under **Build**, then **Permissions**, then **Alexa Skill Messaging**.
4. **"Send Alexa Events" permission.** On the developer console, the skill's **Build**, then **Permissions** page must have **Send Alexa Events** switched on. The manifest asks for it (`alexa::async_event:write`), so re-running `deploy_skills.py` restores it.
5. Disable the skill in the Alexa app, wait a minute, then enable and link it again.

## 3. The Echo does not play the audio

Work through these in order:

1. **Ask the skill directly** on the Echo: *"Alexa, ask halifax azan to play azan."*
   - *"I'm not sure"* or *"halifax azan isn't available"* means the custom skill isn't enabled for testing. Open the developer console, then **Halifax Azan**, then **Test**, and set testing to **Development**. You can also re-run `deploy_skills.py`.
   - It responds but stays silent: carry on below.
2. **Check the audio URL in a browser:** `scripts/upload_audio.sh` prints them, and each should download or play (HTTP 200).
   - A **403** means the files weren't uploaded or the name is wrong. They must be exactly `fajr.mp3`, `azan1.mp3` and `azan2.mp3`.
   - HTTPS is required. The CloudFront URL already uses it.
3. **Format.** Re-encode with `scripts/convert_audio.sh`, which makes mono, 24 kHz, 48 kbps MP3s, and upload again. Some VBR files, files with huge embedded artwork, and some odd encodings won't play.
4. `sam logs -n AzanSkillFunction` shows `Playback failed: …`. The error type tells you the cause:
   - `MEDIA_ERROR_INVALID_REQUEST`: bad URL or format.
   - `MEDIA_ERROR_SERVICE_UNAVAILABLE`: CloudFront or S3 can't be reached.
5. **The routine doesn't run at all.** In the Alexa app, open **Routines**, then your routine, then **⋮**, then **History** (if available), or test the routine with the ▶ button.
   - The trigger must be **Azan Trigger, Opens**.
   - The **From** device must be an Echo, not a group.
   - The custom action text must be exactly `ask halifax azan to play azan`.
6. **Sonos / Alexa built into third-party speakers.** These accept the skill but never play its *streams*, so you hear *"Sorry, I'm having trouble…"*. The regular adhan uses spoken-reply audio (`AUDIO_MODE: ssml`), which works there as long as the file is **240 seconds or shorter**. Fajr streams (`FAJR_AUDIO_MODE: audioplayer`), so its routine must use a real Echo.
7. **Speaker groups.** Skill audio can't play on multi-room music groups. Use one routine per Echo; see SETUP step 11.
8. **Do Not Disturb** stops routines from speaking or playing on some devices. Check **Devices**, then the Echo, then **Do Not Disturb**, and its schedule. Fajr is often inside a DND window.
9. **Volume.** Add a **Volume** action before the custom action.
10. **TV soundbars (e.g. Sonos Arc) stay silent** while other speakers play. The skill log shows the request and reply, but nothing is heard. Things to try: stand at the soundbar and say *"Alexa, ask halifax azan to play azan"*; raise the routine's volume; in the Sonos app turn off **TV Autoplay** for the soundbar; unplug it for 10 seconds. A soundbar in TV standby may also clip very short sounds, so judge it with the real adhan (`test_now.py --real-azan`), not only the test ping.
11. **Echo Show / Echo Spot:** the screen may show "Halifax Azan" briefly. That's normal.

## 4. Kids Mode (Amazon Kids / FreeTime)

Echo devices that have **Amazon Kids** switched on block third-party skills by default, and that includes your own skills in development. You'll hear something like *"Sorry, I can't do that"*, and the routine does nothing.

- **Option A:** turn off Amazon Kids on that Echo. In the Alexa app, go to **Devices**, then the Echo, then **Amazon Kids**, and switch it off.
- **Option B:** keep Amazon Kids on and allow the skill. Open the **Amazon Parent Dashboard** (<https://parents.amazon.com>), then the child, the **⚙ settings** for the device, **Alexa Skills**, and allow **Halifax Azan**. Skills that aren't published may not show up there; in that case use option A or a different Echo.
- Routines on Kids-mode devices can also be limited. Test with `scripts/test_now.py` after you change anything.

## 5. Expired or invalid tokens

The trigger refreshes the Alexa access token automatically, 5 minutes before it expires, and retries once after a 401. Refresh tokens don't expire on their own, but they're revoked if:

- you **disable** the skill or **unlink** it in the Alexa app;
- you **regenerate** the skill messaging secret, or delete and recreate the skill;
- you change the Amazon account password and choose to sign out all devices.

**Symptoms**, in `scripts/test_now.py` output or the Trigger logs:

| Message | Fix |
|---|---|
| `No Alexa tokens stored. Enable the 'Halifax Azan Trigger' skill…` | Link the skill (SETUP step 10). AcceptGrant never succeeded; see section 2. |
| `LWA token request failed (400): invalid_grant` | The refresh token was revoked. **Disable and re-enable** Halifax Azan Trigger in the Alexa app. That sends a new AcceptGrant and stores fresh tokens. |
| `LWA token request failed (401): invalid_client` | The SSM `/halifax-azan/skill/*` values are wrong. Re-run `deploy_skills.py`, then re-link. |
| `…disabled in the Alexa app; re-enable and link it.` | The Event Gateway said `SKILL_DISABLED_EXCEPTION`. The stored tokens were cleared automatically. Re-enable the skill. |
| `Event Gateway returned 403 … INSUFFICIENT_PERMISSION` | The **Send Alexa Events** permission is missing; see section 2.4. Then re-link. |

To look at the stored token state without printing the token values:

```bash
aws dynamodb get-item --region us-east-1 \
  --table-name "$(aws cloudformation describe-stacks --stack-name halifax-azan --region us-east-1 --query "Stacks[0].Outputs[?OutputKey=='StateTableName'].OutputValue" --output text)" \
  --key '{"pk":{"S":"tokens"}}' --projection-expression 'expires_at,updated_at'
```

## 6. Other problems

- **No schedules today.** Check `scripts/run_scheduler.sh --list`, then the scheduler logs. Aladhan may have been down: the job retries 3 times with backoff, and EventBridge retries the run 3 more times. Run `scripts/run_scheduler.sh` by hand to catch up.
- **Times are off by an hour.** Check that `AZAN_TIMEZONE` is still `America/Halifax`. The scheduler refuses to run if Aladhan resolves the city to a different time zone.
- **Times are off by a few minutes from the masjid.** Use `AZAN_TUNE` (see SETUP, Prayer-time settings) and check with `scripts/dry_run.sh`.
- **The azan plays twice.** You have two routines on the same Echo, or a re-run created an extra schedule. Schedule names are unique per day and prayer, so the second case shouldn't happen.
