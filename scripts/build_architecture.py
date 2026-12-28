"""Draw docs/architecture.svg (and .png, needs Google Chrome): every part of the system and how they talk.

    .venv/bin/python scripts/build_architecture.py
"""
import subprocess
import tempfile
from html import escape
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
W, H = 1660, 1260
BLUE, GOLD, RED, GREY = "#1f63c6", "#b97a00", "#c43a2b", "#7a8597"
KIND = {"home": ("#fff1cf", "#b98a1d"), "aws": ("#ffffff", "#3f6fb0"), "store": ("#dfe8f5", "#3f6fb0"),
        "net": ("#ffffff", "#3c8a5c"), "alexa": ("#ffffff", "#2b8ca3")}
out = []


def zone(x, y, w, h, title, fill, stroke, title_x=18):
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
               f'<text x="{x + title_x}" y="{y + 28}" class="zone" style="fill:{stroke}">{escape(title)}</text>')


def box(kind, x, y, w, title, *lines, h=64):
    fill, stroke = KIND[kind]
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
    top = y + h / 2 - (len(lines) * 17) / 2 + 5
    out.append(f'<text x="{x + w / 2}" y="{top}" class="t">{escape(title)}</text>')
    for i, line in enumerate(lines, 1):
        out.append(f'<text x="{x + w / 2}" y="{top + i * 17}" class="s">{escape(line)}</text>')


def line(color, *points, dotted=False, arrow=True):
    d = "M" + " L".join(f"{x},{y}" for x, y in points)
    style = 'stroke-width="1.7" stroke-dasharray="5 5"' if dotted else 'stroke-width="3"'
    end = f' marker-end="url(#a{color[1:]})"' if arrow else ""
    out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-linejoin="round" {style}{end}/>')


def step(color, n, x, y, text="", side="right"):
    out.append(f'<circle cx="{x}" cy="{y}" r="13" fill="{color}"/><text x="{x}" y="{y + 5}" class="n">{n}</text>')
    if text:
        anchor, tx = ("start", x + 19) if side == "right" else ("end", x - 19)
        out.append(f'<text x="{tx}" y="{y + 5}" class="l" text-anchor="{anchor}">{escape(text)}</text>')


def note(x, y, text, anchor="start"):
    out.append(f'<text x="{x}" y="{y}" class="q" text-anchor="{anchor}">{escape(text)}</text>')


zone(20, 20, 780, 120, "Internet", "#eaf6ef", "#2f7a4f")
zone(20, 170, 1050, 760, "Your AWS account (us-east-1)", "#eef4fd", "#2c5a99", title_x=430)
zone(1160, 20, 480, 910, "Amazon Alexa cloud", "#e8f6f9", "#1f7489")
zone(20, 980, 1620, 150, "Your home", "#fffaee", "#94700f")

# supporting links first, so the main flows sit on top
G = dict(dotted=True)
line(GREY, (150, 205), (150, 122), **G)                                       # budget -> email
line(GREY, (890, 384), (890, 440), (670, 440), (670, 470), **G)               # trigger -> secrets
line(GREY, (670, 440), (430, 440), (430, 470), **G)                           # trigger -> app table
line(GREY, (970, 384), (970, 470), **G)                                       # trigger -> state
line(GREY, (970, 620), (970, 534), **G)                                       # azan skill -> state
line(GREY, (700, 620), (700, 580), (880, 580), (880, 534), **G)               # smart home -> state
line(GREY, (340, 790), (340, 580), (150, 580), (150, 534), **G)               # api -> logs
line(GREY, (480, 790), (480, 560), (640, 560), (640, 534), **G)               # api -> secrets
line(GREY, (1510, 790), (1510, 735), (670, 735), (670, 684), **G)             # smart home skill -> its lambda
line(GREY, (1605, 822), (1624, 822), (1624, 352), (1605, 352), **G)           # smart home skill -> sensors
line(GREY, (670, 1030), (670, 930), **G)                                      # mac -> aws
line(GREY, (770, 1062), (1175, 1062), (1175, 930), **G)                       # mac -> alexa

line(BLUE, (250, 352), (310, 352))
line(BLUE, (410, 320), (410, 122))
line(BLUE, (510, 352), (570, 352))
line(GOLD, (770, 352), (830, 352))
line(GOLD, (930, 320), (930, 92), (1190, 92))
line(GOLD, (1030, 352), (1190, 352))
line(GOLD, (1380, 352), (1415, 352))
line(GOLD, (1510, 384), (1510, 470))
line(GOLD, (1510, 534), (1510, 652), (1380, 652))
line(GOLD, (1190, 652), (1030, 652))
line(GOLD, (1240, 684), (1240, 822), (1030, 822))
line(GOLD, (830, 822), (770, 822))
line(GOLD, (1330, 684), (1330, 1030))
line(RED, (150, 1030), (150, 854))
line(RED, (150, 790), (150, 704))
line(RED, (250, 822), (310, 822))
line(RED, (410, 790), (410, 534))
line(RED, (510, 822), (540, 822), (540, 410), (850, 410), (850, 384))

box("net", 50, 58, 200, "Your email")
box("net", 310, 58, 200, "Aladhan API", "prayer times for Halifax")
box("aws", 50, 205, 200, "AWS Budgets", "emails you near $3 a month")
box("aws", 50, 320, 200, "EventBridge Scheduler", "every night at 00:05")
box("aws", 310, 320, 200, "Scheduler (Lambda)", "plans the day")
box("aws", 570, 320, 200, "EventBridge Scheduler", "5 one-time alarms")
box("aws", 830, 320, 200, "Trigger (Lambda)", "opens and closes sensors")
box("store", 50, 470, 200, "CloudWatch Logs", "who got each azan, 14 days")
box("store", 310, 470, 200, "App table (DynamoDB)", "switches, names, history")
box("store", 570, 470, 200, "Parameter Store (SSM)", "encrypted secrets")
box("store", 830, 470, 200, "State table (DynamoDB)", "last prayer, sensors, tokens")
box("store", 50, 640, 200, "S3 bucket", "the app's screens")
box("aws", 570, 620, 200, "Smart home (Lambda)", "describes the sensors")
box("aws", 830, 620, 200, "Azan skill (Lambda)", "picks the recording")
box("aws", 50, 790, 200, "CloudFront", "the app's web address")
box("aws", 310, 790, 200, "App API (Lambda)", "checks your passcode")
box("store", 570, 790, 200, "S3 bucket", "azan recordings (MP3)")
box("aws", 830, 790, 200, "CloudFront", "the recordings' address")
box("alexa", 1190, 60, 190, "Login with Amazon", "access tokens")
box("alexa", 1190, 320, 190, "Event Gateway", "receives sensor changes")
box("alexa", 1415, 312, 190, "Virtual sensors", "Azan Trigger, Fajr Trigger,", "Azan Stop", h=80)
box("alexa", 1415, 470, 190, "Your routines", "made in the Alexa app")
box("alexa", 1190, 620, 190, "Custom skill", "“halifax azan”")
box("alexa", 1415, 790, 190, "Smart home skill", "owns the sensors")
box("home", 50, 1030, 200, "Your iPhone", "azan app on Home Screen", h=72)
box("home", 570, 1030, 200, "Your Mac", "deploy and setup scripts", h=72)
box("home", 1190, 1030, 415, "Your speakers", "Echo Dot: Fajr", "Sonos Arc and three Era 300s: Dhuhr, Asr, Maghrib, Isha", h=72)

step(BLUE, 1, 280, 334)
step(BLUE, 2, 410, 262, "get today's times")
step(BLUE, 3, 540, 334)
step(GOLD, 4, 800, 334)
step(GOLD, 5, 930, 232, "fresh token", "left")
step(GOLD, 6, 1112, 352)
note(1112, 330, "sensor", "middle")
step(GOLD, 7, 1510, 430, "starts", "left")
step(GOLD, 8, 1510, 580, "“play azan”", "left")
step(GOLD, 9, 1112, 652)
note(1112, 630, "which one?", "middle")
step(GOLD, 10, 1112, 822)
note(1112, 800, "fetch MP3", "middle")
step(GOLD, 11, 1330, 880, "azan plays")
step(RED, "A", 150, 906, "open the app")
step(RED, "B", 280, 804)
step(RED, "C", 410, 700, "status", "left")
step(RED, "D", 540, 600, "")
note(560, 605, "ping, Stop")
note(682, 962, "deploys")
note(930, 1054, "publishes the skills")
note(690, 728, "finds the sensors")

x = 40
for color, text in ((BLUE, "1–3  Every night: look up times, set alarms"), (GOLD, "4–11  At each prayer: alarm to sound"),
                    (RED, "A–D  When you use the phone app"), (GREY, "Dotted: setup, storage and support")):
    dash = ' stroke-dasharray="5 5"' if color == GREY else ""
    out.append(f'<path d="M{x},1178 h44" stroke="{color}" stroke-width="4"{dash}/><text x="{x + 54}" y="1183" class="l">{text}</text>')
    x += 420
out.append('<text x="40" y="1222" class="s" style="text-anchor:start">Stop in the app follows D, 5, 6 and 7 using the Azan Stop sensor; '
           'its routine then tells the speakers to stop.</text>')

markers = "".join(f'<marker id="a{c[1:]}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="{m}" markerHeight="{m}" orient="auto">'
                  f'<path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>' for c, m in ((BLUE, 4.5), (GOLD, 4.5), (RED, 4.5), (GREY, 6)))
svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Halifax Azan system diagram">
<style>text{{font-family:-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;fill:#182234}}.zone{{font-size:18px;font-weight:700}}
.t{{font-size:15px;font-weight:600;text-anchor:middle}}.s{{font-size:13px;fill:#46536a;text-anchor:middle}}
.l,.q{{font-size:14px;paint-order:stroke;stroke:#fff;stroke-width:4px}}.q{{fill:#46536a}}
.n{{font-size:14px;font-weight:700;fill:#fff;text-anchor:middle}}</style>
<defs>{markers}</defs><rect width="{W}" height="{H}" fill="#fff"/>
{chr(10).join(o for o in out if o)}
</svg>
"""
(DOCS / "architecture.svg").write_text(svg)
with tempfile.TemporaryDirectory() as tmp:
    page = Path(tmp) / "a.html"
    page.write_text(f"<!DOCTYPE html><meta charset='utf-8'><style>body{{margin:0}}svg{{display:block}}</style>{svg}")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                    f"--window-size={W},{H}", f"--user-data-dir={tmp}/profile", f"--screenshot={DOCS / 'architecture.png'}", page.as_uri()],
                   check=True, capture_output=True, timeout=60)
print("Wrote docs/architecture.svg and docs/architecture.png")
