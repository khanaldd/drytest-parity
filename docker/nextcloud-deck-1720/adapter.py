"""The probes' view of the nextcloud-deck-1720 server: the cards of every board, as one plain list.

Deck's API gives cards only board by board and list by list. GET /cards goes through them and counts the ticked boxes in each
description ("- [x]"). GET /health."""

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
USER = os.environ["NEXTCLOUD_USER"]
BASIC = "Basic " + base64.b64encode(f"{USER}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()


BOX = r"(?m)^\s*[-*+] \[[ xX]\]"
TICKED = r"(?m)^\s*[-*+] \[[xX]\]"


def ask(method, path, body=None, headers=None):
    request = urllib.request.Request(BASE + path, None if body is None else body.encode(), {"Authorization": BASIC, **(headers or {})}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, reply.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def deck(path):
    status, answer = ask("GET", "/index.php/apps/deck/api/v1.0" + path, headers={"OCS-APIRequest": "true", "Accept": "application/json"})
    if status != 200:
        raise RuntimeError(f"Deck answered {path} with HTTP {status}")
    return json.loads(answer)


def cards():
    found = []
    for board in deck("/boards"):
        if board.get("deletedAt") or board["title"] == "Personal":  # Deck's own example, made for every account
            continue
        for stack in deck(f"/boards/{board['id']}/stacks"):
            for card in stack.get("cards") or []:
                text = card.get("description") or ""
                found.append({"board": board["title"], "list": stack["title"], "title": card["title"], "description": text,
                              "boxes": len(re.findall(BOX, text)), "ticked": len(re.findall(TICKED, text))})
    return sorted(found, key=lambda card: (card["board"], card["list"], card["title"]))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        views = {"/health": lambda: {"ok": True}, "/cards": cards}
        view = views.get(urllib.parse.urlparse(self.path).path)
        try:
            status, answer = (200, view()) if view else (404, {"error": "unknown path"})
        except Exception as error:  # a server that is still starting, or did not answer
            status, answer = 502, {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
