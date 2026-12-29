"""The probes' view of the nextcloud-deck-204 server: the cards of every board, as one plain list: GET /cards (HTTP Basic), GET /health.

One entry per card: board, list, title, the due day and time as the server holds them (UTC), whether the card was moved to another list, and
the due time it had just before its last move. Deck keeps no such history, so the adapter looks at the cards every two seconds, and at
each question, and remembers what it saw; a new server starts with a new adapter. Read only."""
import base64
import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
BASIC = "Basic " + base64.b64encode(f"{os.environ['NEXTCLOUD_USER']}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()
LOCK = threading.Lock()
SEEN = {}  # card id -> the list and the due time seen last, and what was found out about its last move


def deck(path):
    request = urllib.request.Request(BASE + "/index.php/apps/deck/api/v1.0" + path,
                                     headers={"Authorization": BASIC, "OCS-APIRequest": "true", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.load(reply)


def moment(value):
    """The due date as (day, time) in UTC; empty strings without one."""
    if not value:
        return "", ""
    at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    at = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    return at.strftime("%Y-%m-%d"), at.strftime("%H:%M")


def cards():
    with LOCK:
        found = []
        for board in deck("/boards"):
            if board.get("deletedAt"):
                continue
            for stack in deck(f"/boards/{board['id']}/stacks"):
                for card in stack.get("cards") or []:
                    if card.get("deletedAt"):
                        continue
                    day, at = moment(card.get("duedate"))
                    known = SEEN.setdefault(card["id"], {"stack": stack["id"], "time": at, "moved": False, "before": ""})
                    if known["stack"] != stack["id"]:
                        known.update(stack=stack["id"], moved=True, before=known["time"])
                    known["time"] = at
                    found.append({"board": board["title"], "list": stack["title"], "title": card["title"], "due_day": day, "due_time": at,
                                  "moved": known["moved"], "time_before_move": known["before"]})
        return found


def watch():
    while True:
        try:
            cards()
        except (OSError, KeyError, ValueError):  # the server is still starting
            pass
        time.sleep(2)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            return self.answer(200, {"ok": True})
        if self.headers.get("Authorization") != BASIC:
            return self.answer(401, {"error": "sign in"})
        if self.path.split("?")[0] != "/cards":
            return self.answer(404, {"error": "unknown path"})
        try:
            self.answer(200, cards())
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
    threading.Thread(target=watch, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
