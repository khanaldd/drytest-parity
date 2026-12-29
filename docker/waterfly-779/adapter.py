"""The probes' view of Firefly III's transactions, as plain JSON (GET /transactions, GET /user).

Firefly III answers with the time of a transaction and with the moment it was stored, but the tool's rules cannot subtract one from the
other. "minutes_before_stored" is that difference: a few minutes (the time it takes to fill in the form) when the form's own date and
time are the present ones, 60 more in winter and 120 more in summer when they are UTC in place of Oslo's time. The account's opening
balance is left out. The Authorization header of the tool goes on to Firefly III; nothing is kept here."""

import json
import os
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FIREFLY = os.environ["FIREFLY"]


def ask(path, authorization):
    request = urllib.request.Request(FIREFLY + path, headers={"Authorization": authorization, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=12) as reply:
        return json.load(reply)


def transactions(authorization):
    rows = []
    for group in ask("/api/v1/transactions?limit=100", authorization)["data"]:
        stored = datetime.fromisoformat(group["attributes"]["created_at"])
        for split in group["attributes"]["transactions"]:
            if split["type"] == "opening balance":
                continue
            minutes = round((stored - datetime.fromisoformat(split["date"])).total_seconds() / 60)
            rows.append({"description": split["description"], "type": split["type"], "amount": f"{float(split['amount']):.2f}",
                         "source": split["source_name"], "destination": split["destination_name"], "date": split["date"],
                         "minutes_before_stored": minutes})
    return rows


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        authorization = self.headers.get("Authorization", "")
        try:
            if self.path == "/transactions":
                status, answer = 200, transactions(authorization)
            elif self.path == "/user":
                status, answer = 200, {"id": ask("/api/v1/about/user", authorization)["data"]["id"]}
            else:
                status, answer = 404, {"error": "unknown path"}
        except urllib.error.HTTPError as exc:
            status, answer = exc.code, {"error": f"Firefly III answered {exc.code}"}
        except OSError as exc:
            status, answer = 502, {"error": type(exc).__name__}
        body = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
