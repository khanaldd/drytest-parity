"""Lists, for the tool's probes, the reminders set for messages in the user's Talk conversations: GET /reminders (HTTP Basic), GET /health.

One entry per message with a reminder: the day and time it is set for, its weekday, and whether that is the weekday of the day on which
the message was written. Days are those of the computer the test runs on: the recipe leaves its distance from UTC in ZONE. Read only."""
import base64
import json
import os
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
BASIC = "Basic " + base64.b64encode(f"{os.environ['NEXTCLOUD_USER']}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()
ZONE = "/tmp/seconds-ahead-of-utc"


def ask(path):
    request = urllib.request.Request(BASE + path, headers={"Authorization": BASIC, "OCS-APIRequest": "true", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            return json.load(reply)["ocs"]["data"] if reply.status == 200 else []
    except urllib.error.HTTPError as exc:
        if exc.code in (304, 404):  # a conversation without messages, a message without a reminder
            return []
        raise


def reminders():
    with open(ZONE, encoding="utf-8") as file:
        ahead = int(file.read())
    found = []
    for room in ask("/ocs/v2.php/apps/spreed/api/v4/room"):
        if room["type"] == 4:  # Talk's own "Talk updates" conversation
            continue
        for message in ask(f"/ocs/v2.php/apps/spreed/api/v1/chat/{room['token']}?lookIntoFuture=0&limit=100"):
            if message.get("systemMessage"):
                continue
            reminder = ask(f"/ocs/v2.php/apps/spreed/api/v1/chat/{room['token']}/{message['id']}/reminder")
            if not reminder:
                continue
            at, written = time.gmtime(int(reminder["timestamp"]) + ahead), time.gmtime(int(message["timestamp"]) + ahead)
            found.append({"room": room["displayName"], "message": message["message"], "at": time.strftime("%Y-%m-%d %H:%M", at),
                          "weekday": time.strftime("%A", at), "todays_weekday": at.tm_wday == written.tm_wday})
    return found


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            return self.answer(200, {"ok": True})
        if self.headers.get("Authorization") != BASIC:
            return self.answer(401, {"error": "sign in"})
        if self.path.split("?")[0] != "/reminders":
            return self.answer(404, {"error": "unknown path"})
        try:
            self.answer(200, reminders())
        except (OSError, KeyError, ValueError) as exc:
            self.answer(502, {"error": f"{type(exc).__name__}: {exc}"})

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
