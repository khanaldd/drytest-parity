"""The probes' view of a qBittorrent server's torrents, as plain JSON.

Its API wants a session cookie, which a probe (one GET) cannot get. GET /torrents: name, management mode, folder and
category of every torrent; GET /health answers once the test's account can sign in."""

import http.cookiejar
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = "http://qbittorrent:12100/api/v2"
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def ask(path, fields=None):
    data = None if fields is None else urllib.parse.urlencode(fields).encode()
    with OPENER.open(urllib.request.Request(BASE + path, data), timeout=10) as reply:
        return reply.read().decode()


def torrents(_headers):
    try:
        text = ask("/torrents/info")
    except urllib.error.HTTPError as error:
        if error.code != 403:
            raise
        ask("/auth/login", {"username": os.environ["QB_USER"], "password": os.environ["QB_PASSWORD"]})
        text = ask("/torrents/info")
    return [{"name": t["name"], "auto_tmm": t["auto_tmm"], "save_path": t["save_path"], "category": t["category"]}
            for t in sorted(json.loads(text), key=lambda t: t["name"])]


PATHS = {"/health": lambda headers: {"torrents": len(torrents(headers))}, "/torrents": torrents}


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
