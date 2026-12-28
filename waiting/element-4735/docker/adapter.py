"""Lists the polls of the server for the probes: Synapse stores them under a name with dots in it, which a probe cannot spell.

GET /polls: room, question, answers, how many answers there are, and how many of them repeat an earlier one or are empty, of every poll in a
room that is not encrypted. GET /health: whether Synapse knows the account. Both pass the caller's own Authorization header on."""

import json
import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

POLL = "org.matrix.msc3381.poll.start"
TEXT = "org.matrix.msc1767.text"


def ask(path, header):
    request = urllib.request.Request("http://synapse:8008" + path, headers={"Authorization": header})
    with urllib.request.urlopen(request, timeout=15) as answer:
        return json.load(answer)


def words(part):
    return str(part.get(TEXT) or part.get("body") or "").strip()


def polls(header):
    found = []
    for room in ask("/_synapse/admin/v1/rooms?limit=50", header)["rooms"]:
        name = urllib.parse.quote(room["room_id"], safe="")
        for event in ask(f"/_matrix/client/r0/rooms/{name}/messages?dir=b&limit=100", header)["chunk"]:
            poll = (event.get("content") or {}).get(POLL)
            if poll:
                answers = [words(answer) for answer in poll.get("answers") or []]
                wrong = sum(1 for i, answer in enumerate(answers) if not answer or answer in answers[:i])
                found.append({"room": room.get("name") or "", "question": words(poll.get("question") or {}), "answers": answers,
                              "answer_count": len(answers), "repeated_or_empty": wrong})
    return found


def health(header):
    return ask("/_matrix/client/r0/account/whoami", header)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        view = {"/polls": polls, "/health": health}.get(self.path.split("?")[0])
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
