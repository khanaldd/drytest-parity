"""Lists, for the tool's probes, what the user wrote in the Talk conversations: GET /messages (HTTP Basic), GET /health.

One entry per message of the user: the conversation, the text (a mention is shown as @name), the people it mentions, and whether the name of the
other person, Mira Holm, stands in it as plain text without a mention of her. Read only."""
import base64
import json
import os
import re
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
USER = os.environ["NEXTCLOUD_USER"]
BASIC = "Basic " + base64.b64encode(f"{USER}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()
PERSON, PERSON_NAME = "mira", re.compile(r"\bmira\b", re.IGNORECASE)


def ask(path):
    request = urllib.request.Request(BASE + path, headers={"Authorization": BASIC, "OCS-APIRequest": "true", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            return json.load(reply)["ocs"]["data"] if reply.status == 200 else []
    except urllib.error.HTTPError as exc:
        if exc.code in (304, 404):  # a conversation without messages, a message without a reminder
            return []
        raise


def messages():
    found = []
    for room in ask("/ocs/v2.php/apps/spreed/api/v4/room"):
        for message in ask(f"/ocs/v2.php/apps/spreed/api/v1/chat/{room['token']}?lookIntoFuture=0&limit=100&setReadMarker=0"):
            if message.get("systemMessage") or message.get("actorId") != USER or message.get("messageType") == "comment_deleted":
                continue
            text, people, parts = message["message"], [], message.get("messageParameters") or {}
            plain = text
            for key, part in (parts.items() if isinstance(parts, dict) else ()):
                if key.startswith("mention-"):
                    people.append(part.get("mention-id") or part.get("id"))
                    text, plain = text.replace("{" + key + "}", "@" + str(part.get("name"))), plain.replace("{" + key + "}", "")
            found.append({"room": room["displayName"], "message": text, "mentions": sorted(people),
                          "name_without_mention": PERSON not in people and bool(PERSON_NAME.search(plain))})
    return found


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            return self.answer(200, {"ok": True})
        if self.headers.get("Authorization") != BASIC:
            return self.answer(401, {"error": "sign in"})
        if self.path.split("?")[0] != "/messages":
            return self.answer(404, {"error": "unknown path"})
        try:
            self.answer(200, messages())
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
