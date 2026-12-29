"""The probes' view of Docspell's items, as plain JSON: GET /items, the name and the state of each; GET /health.

Docspell wants a token from a sign-in that ends after minutes, which a probe (one GET) cannot get. An item is in its list only when Docspell
has worked on the uploaded file, which takes some minutes."""

import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = "http://restserver:7880/api/v1"
SESSION = {}


def ask(path, body=None):
    request = urllib.request.Request(BASE + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", **SESSION})
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.loads(reply.read())


def sign_in():
    SESSION.clear()
    answer = ask("/open/auth/login", {"account": os.environ["DOCSPELL_USER"], "password": os.environ["DOCSPELL_PASSWORD"]})
    if not answer.get("token"):
        raise ValueError("Docspell does not let the account in")
    SESSION["X-Docspell-Auth"] = answer["token"]


def items():
    if not SESSION:
        sign_in()
    try:
        found = ask("/sec/item/search?q=")
    except urllib.error.HTTPError:  # the token has ended
        sign_in()
        found = ask("/sec/item/search?q=")
    return sorted(({"name": item["name"], "state": item["state"]} for group in found["groups"] for item in group["items"]),
                  key=lambda item: item["name"])


PATHS = {"/health": lambda: {"items": len(items())}, "/items": items}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        try:
            read = PATHS.get(self.path.split("?")[0])
            status, body = (200, read()) if read else (404, {"error": "unknown path"})
        except Exception as exc:  # noqa: BLE001 - the server is not ready or answered an error
            status, body = 502, {"error": f"{type(exc).__name__}: {exc}"[:300]}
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
