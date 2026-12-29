"""The probes' view of Shiori's bookmarks, as plain JSON, with the title that was sent when the page was saved.

Shiori wants a token from a sign-in, which a probe (one GET) cannot get. Its own list has the address as title for a moment after every
save without a title, and for good when it could not read the page; so the title in the request that saved the page is shown beside it
(nginx writes the requests down). GET /bookmarks, /health."""

import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SESSION = {}


def ask(path, body=None):
    request = urllib.request.Request("http://shiori:8080" + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **SESSION})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return json.loads(reply.read())


def sign_in():
    answer = ask("/api/v1/auth/login", {"username": os.environ["SHIORI_USER"], "password": os.environ["SHIORI_PASSWORD"],
                                        "remember_me": True})
    SESSION["Authorization"] = "Bearer " + (answer.get("message") or answer)["token"]


def plain(url):
    return str(url or "").split("#")[0].rstrip("/")


def sent():
    """Address -> the title in the last request that saved it; "" when the request had none."""
    found = {}
    try:
        lines = open("/sent/bookmarks.log", encoding="utf-8").read().splitlines()
    except FileNotFoundError:
        return found
    for line in lines:
        try:
            entry = json.loads(line)
            body = json.loads(entry["body"])
        except ValueError:
            continue
        if entry["method"] == "POST" and isinstance(body, dict) and body.get("url"):
            found[plain(body["url"])] = str(body.get("title") or "")
    return found


def listed():
    if not SESSION:
        sign_in()
    try:
        return ask("/api/bookmarks")["bookmarks"] or []
    except urllib.error.HTTPError:
        SESSION.clear()
        sign_in()
        return ask("/api/bookmarks")["bookmarks"] or []


def bookmarks():
    titles = sent()
    return [{"url": item["url"], "title": item["title"], "sent_title": titles.get(plain(item["url"]), "")} for item in listed()]


PATHS = {"/health": lambda: {"bookmarks": len(listed())}, "/bookmarks": bookmarks}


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
