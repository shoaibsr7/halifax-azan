"""Try the phone app on this Mac with sample data. Nothing here reaches AWS or a speaker.

    .venv/bin/python scripts/preview_app.py      # http://localhost:8765  (passcode is in tests/app_fakes.py)
"""
import os
import sys
import time
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
os.environ.update(TRIGGER_LOGS="trigger", SKILL_LOGS="skill", SCHEDULE_GROUP="preview")

from app_fakes import DOT, SONOS, TZ, make_app  # noqa: E402
from azan.app_api import route  # noqa: E402

# PREVIEW_TIME=14:21 opens the app in the middle of Asr
hour, minute = map(int, os.environ.get("PREVIEW_TIME", "15:00").split(":"))
start = datetime.now(TZ).replace(hour=hour, minute=minute, second=0)
offset = start.timestamp() - time.time()
app = make_app(start, clock=lambda: time.time() + offset)


def invoke(payload):
    now = datetime.fromtimestamp(app.clock(), TZ)
    if payload.get("action") == "stop":
        app._state.last = {**(app._state.last or {}), "stopped_at": int(app.clock())}
    elif payload.get("action"):
        on = payload["action"] == "arm_test"
        app._state.last = {"test_sound": True, "test_until": int(app.clock()) + 600} if on else None
    else:
        app.logs.add_run(now, payload["prayer"], [DOT] if payload["prayer"] == "fajr" else SONOS, test=True)


app._invoke = invoke


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args):
        super().__init__(*args, directory=str(ROOT / "app"))

    def api(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0)).decode()
        r = route({"requestContext": {"http": {"method": self.command}}, "rawPath": self.path, "headers": dict(self.headers),
                   "cookies": (self.headers.get("cookie") or "").split("; "), "body": body}, app)
        self.send_response(r["statusCode"])
        for k, v in [*r["headers"].items(), *(("set-cookie", c) for c in r.get("cookies", []))]:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(r["body"].encode())

    def do_GET(self):
        self.api() if self.path.startswith("/api/") else super().do_GET()

    do_POST = api


ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
