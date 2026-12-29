"""Lists the messages of the server for the probes.

GET /messages: of each message in a room that is not encrypted the room, the sender, the text, whether it is part of a thread, and whether it
is a copy: the text of an earlier message of a thread once more, sent by the caller. A forwarded message is such a copy.
GET /health: whether Synapse knows the account. Both pass the caller's own Authorization header on."""

import json
import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def ask(path, header):
    request = urllib.request.Request("http://synapse:8008" + path, headers={"Authorization": header})
    with urllib.request.urlopen(request, timeout=15) as answer:
        return json.load(answer)


def rooms(header):
    """Every room of the caller with its messages, the oldest first."""
    mine = ask("/_matrix/client/r0/joined_rooms", header)["joined_rooms"]
    for room in ask("/_synapse/admin/v1/rooms?limit=50", header)["rooms"]:
        if room["room_id"] not in mine:
            continue
        name = urllib.parse.quote(room["room_id"], safe="")
        events = ask(f"/_matrix/client/r0/rooms/{name}/messages?dir=b&limit=200", header)["chunk"]
        yield room.get("name") or "", [e for e in reversed(events) if e.get("type") == "m.room.message" and e.get("content")]


def messages(header):
    me = health(header)["user_id"]
    listed = sorted(((event.get("origin_server_ts") or 0, room, event) for room, events in rooms(header) for event in events), key=lambda item: item[0])
    found, told = [], set()
    for _, room, event in listed:
        content = event["content"]
        text = str(content.get("body") or "").strip()
        in_thread = (content.get("m.relates_to") or {}).get("rel_type") == "m.thread"
        found.append({"room": room, "sender": event["sender"], "text": text, "in_thread": in_thread, "copy": event["sender"] == me and text in told})
        if in_thread:
            told.add(text)
    return found


def health(header):
    return ask("/_matrix/client/r0/account/whoami", header)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        view = {"/messages": messages, "/health": health}.get(self.path.split("?")[0])
        try:
            status, found = (200, view(self.headers.get("Authorization") or "")) if view else (404, {"error": "unknown path"})
        except Exception as error:  # noqa: BLE001 - Synapse is still starting, or refused
            status, found = getattr(error, "code", 502), {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
