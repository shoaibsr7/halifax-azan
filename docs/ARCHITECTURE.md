# How everything fits together

Every part of the system: your home, your AWS account, Amazon's Alexa cloud and the wider internet. Follow the numbers.

![System diagram](architecture.svg)

**Every night (1–3, blue).** At 00:05 an alarm starts the Scheduler, which gets the day's times from the Aladhan API and sets five one-time alarms.

**At each prayer (4–11, gold).**

- **4.** The alarm starts the Trigger. It checks the prayer isn't switched off in the app.
- **5–6.** It gets a fresh access token if needed, then tells Alexa that a sensor opened.
- **7–8.** Alexa runs every routine that watches that sensor. Each one asks the custom skill to play the azan on its own speaker.
- **9–11.** The skill's code picks the recording, Alexa fetches the MP3, and the speaker plays it.

**The phone app (A–D, red).** The app loads from CloudFront. Its requests go to the App API, which checks the sign-in, reads and changes settings, and asks the Trigger to ping, start test mode or stop.

**Stop** follows D, 5, 6 and 7 with the **Azan Stop** sensor. The routine then tells the speakers to stop (SETUP step 19).

For what is stored where, see the [data model](ERD.md). Redraw this diagram with `.venv/bin/python scripts/build_architecture.py`.
