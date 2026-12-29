"""The probes' view of the keepit-22 server: the notes with the texts of their list items.

keepIT's API wants a token that lasts 15 minutes, and it takes only ten sign-ins a minute; the adapter signs in with the test's account
and keeps the token for ten. GET /notes: title, the items' texts in their order, their number, and the longest text by itself. A plain
note has no items. GET /health."""

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["KEEPIT_URL"].rstrip("/")
session = {"token": "", "until": 0.0}
lock = threading.Lock()


def ask(path, body=None):
    headers = {"Accept": "application/json"}
    if body is None:
        headers["Authorization"] = f"Bearer {session['token']}"
    else:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, None if body is None else json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.loads(reply.read())


def notes():
    with lock:
        if time.monotonic() > session["until"]:
            answer = ask("/api/auth/login", {"email": os.environ["KEEPIT_EMAIL"], "password": os.environ["KEEPIT_PASSWORD"]})
            session.update(token=answer["accessToken"], until=time.monotonic() + 600)
        try:
            stored = ask("/api/notes")
        except urllib.error.HTTPError as error:
            if error.code == 401:
                session["until"] = 0.0  # the next question signs in again
            raise
    found = []
    for note in stored:
        items = [item.get("text") or "" for item in sorted(note.get("checklistItems") or [], key=lambda item: item.get("order") or 0)]
        found.append({"title": note.get("title") or "", "items": items, "number_of_items": len(items), "longest_item": max(items, key=len, default="")})
    return sorted(found, key=lambda note: note["title"])


VIEWS = {"/health": lambda: {"ok": True}, "/notes": notes}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - the name http.server calls
        view = VIEWS.get(urllib.parse.urlparse(self.path).path)
        try:
            status, answer = (200, view()) if view else (404, {"error": "unknown path"})
        except Exception as error:  # noqa: BLE001 - a server that is still starting, or did not answer
            status, answer = 502, {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
