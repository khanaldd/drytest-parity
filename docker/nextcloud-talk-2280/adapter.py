"""Lists, for the tool's probes, the files shown in the user's Talk conversations: GET /pictures (HTTP Basic), GET /health.

One entry per conversation and stored file: its name, path and size as Talk gives them, and how many messages show it. Read only."""
import base64
import json
import os
import urllib.error
import urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
BASIC = "Basic " + base64.b64encode(f"{os.environ['NEXTCLOUD_USER']}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()


def ask(path):
    request = urllib.request.Request(BASE + path, headers={"Authorization": BASIC, "OCS-APIRequest": "true", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            return json.load(reply)["ocs"]["data"] if reply.status == 200 else []
    except urllib.error.HTTPError as exc:
        if exc.code == 304:  # a conversation without messages
            return []
        raise


def pictures():
    found = []
    for room in ask("/ocs/v2.php/apps/spreed/api/v4/room"):
        if room["type"] == 4:  # Talk's own "Talk updates" conversation
            continue
        files = [message["messageParameters"]["file"] for message in ask(f"/ocs/v2.php/apps/spreed/api/v1/chat/{room['token']}?lookIntoFuture=0&limit=100")
                 if isinstance(message.get("messageParameters"), dict) and "file" in message["messageParameters"]]
        times = Counter(str(file["id"]) for file in files)
        for file in {str(file["id"]): file for file in files}.values():
            found.append({"room": room["displayName"], "name": file.get("name"), "path": file.get("path"), "size": int(file.get("size") or 0),
                          "messages": times[str(file["id"])]})
    return found


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            return self.answer(200, {"ok": True})
        if self.headers.get("Authorization") != BASIC:
            return self.answer(401, {"error": "sign in"})
        if self.path.split("?")[0] != "/pictures":
            return self.answer(404, {"error": "unknown path"})
        try:
            self.answer(200, pictures())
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
