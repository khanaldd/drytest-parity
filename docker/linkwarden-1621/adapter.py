"""The probes' view of Linkwarden's links: each saved page once, with how often it is saved.

GET /pages: the address, the names it was saved under and the number of links with this address. GET /health: whether the test's account
can sign in."""

import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = "http://linkwarden:3000/api/v1"
SESSION = {}


def ask(path, body=None):
    request = urllib.request.Request(BASE + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", **SESSION})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.loads(reply.read())["response"]


def sign_in():
    if not SESSION:
        account = {"username": os.environ["LINKWARDEN_USER"], "password": os.environ["LINKWARDEN_PASSWORD"], "sessionName": "probes"}
        SESSION["Authorization"] = "Bearer " + ask("/session", account)["token"]


def links():
    """All links, page by page: Linkwarden gives some dozens at a time."""
    sign_in()
    found, cursor = [], ""
    for _ in range(40):
        part = ask("/links?sort=0" + cursor)
        found += part
        if not part:
            break
        cursor = f"&cursor={part[-1]['id']}"
    return {link["id"]: link for link in found}.values()


def pages():
    saved = {}
    for link in links():
        saved.setdefault((link.get("url") or "").rstrip("/"), []).append(link.get("name") or "")
    return [{"url": url, "names": sorted(names), "times_saved": len(names)} for url, names in sorted(saved.items())]


def health():
    sign_in()
    ask("/collections")
    return {"up": True}


VIEWS = {"/pages": pages, "/health": health}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        view = VIEWS.get(self.path.split("?")[0])
        try:
            status, found = (200, view()) if view else (404, {"error": "unknown path"})
        except Exception as error:  # noqa: BLE001 - Linkwarden is still starting, or refused
            SESSION.clear()
            status, found = 502, {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
