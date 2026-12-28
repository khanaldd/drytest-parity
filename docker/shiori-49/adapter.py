"""The probes' view of Shiori's bookmarks, as plain JSON, with whether an archive was asked for and is missing.

Shiori wants a session from a sign-in, which a probe (one GET) cannot get. It makes an archive some seconds after it stored the
bookmark, so a missing one counts only 10 seconds after the bookmark was first seen (a right one took up to 5); and it counts only if the request that saved
the bookmark asked for one (createArchive from the app before the fix, create_archive from the website). GET /bookmarks, /health."""

import json
import os
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FIRST_SEEN = {}
SESSION = {}


def ask(path, body=None):
    request = urllib.request.Request("http://shiori:8080" + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **SESSION})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return json.loads(reply.read())


def sign_in():
    message = ask("/api/v1/auth/login", {"username": os.environ["SHIORI_USER"], "password": os.environ["SHIORI_PASSWORD"],
                                         "remember_me": True})["message"]
    SESSION.update({"X-Session-Id": message["session"], "Authorization": f"Bearer {message['token']}"})


def plain(url):
    return str(url or "").split("#")[0].rstrip("/")


def asked():
    """The addresses that were saved with the wish for an archive."""
    found = set()
    try:
        lines = open("/sent/bookmarks.log", encoding="utf-8").read().splitlines()
    except FileNotFoundError:
        return found
    for line in lines:
        try:
            body = json.loads(json.loads(line)["body"])
        except ValueError:
            continue
        if isinstance(body, dict) and (body.get("createArchive") is True or body.get("create_archive") is True):
            found.add(plain(body.get("url")))
    return found


def bookmarks(_headers):
    if not SESSION:
        sign_in()
    try:
        listed = ask("/api/bookmarks")["bookmarks"] or []
    except urllib.error.HTTPError:
        SESSION.clear()
        sign_in()
        listed = ask("/api/bookmarks")["bookmarks"] or []
    wanted, now, found = asked(), time.time(), []
    for item in listed:
        since = now - FIRST_SEEN.setdefault(item["id"], now)
        found.append({"url": item["url"], "title": item["title"], "public": item["public"], "has_archive": item["hasArchive"],
                      "asked_archive_is_missing": plain(item["url"]) in wanted and not item["hasArchive"] and since >= 10})
    return found


PATHS = {"/health": lambda headers: {"bookmarks": len(bookmarks(headers))}, "/bookmarks": bookmarks}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        try:
            read = PATHS.get(self.path.split("?")[0])
            status, body = (200, read(self.headers)) if read else (404, {"error": "unknown path"})
        except Exception as exc:  # noqa: BLE001 - the server is not ready or answered an error
            status, body = 502, {"error": str(exc)}
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
