"""The probes' view of a qBittorrent server's RSS rules, as plain JSON, and the server's one RSS feed.

Its API wants a session cookie, which a probe (one GET) cannot get. GET /rules: what every RSS download
rule holds; GET /feed.xml: a small feed that is always the same; GET /health answers once the test's account can sign in."""

import http.cookiejar
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = "http://qbittorrent:12200/api/v2"
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def ask(path, fields=None):
    data = None if fields is None else urllib.parse.urlencode(fields).encode()
    with OPENER.open(urllib.request.Request(BASE + path, data), timeout=10) as reply:
        return reply.read().decode()


def rules(_headers):
    try:
        text = ask("/rss/rules")
    except urllib.error.HTTPError as error:
        if error.code != 403:
            raise
        ask("/auth/login", {"username": os.environ["QB_USER"], "password": os.environ["QB_PASSWORD"]})
        text = ask("/rss/rules")
    out = []
    for name, rule in sorted(json.loads(text).items()):
        params = rule.get("torrentParams") or {}
        out.append({"name": name, "layout": rule.get("torrentContentLayout") or params.get("content_layout") or None,
                    "enabled": rule.get("enabled"), "must_contain": rule.get("mustContain") or "",
                    "must_not_contain": rule.get("mustNotContain") or "",
                    "category": rule.get("assignedCategory") or params.get("category") or "",
                    "feeds": len(rule.get("affectedFeeds") or [])})
    return out


FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Parity Feed</title><link>http://adapter:8000/</link><description>Two entries</description>
<item><title>parity-release one</title><guid>parity-1</guid><link>http://adapter:8000/none/1.torrent</link></item>
<item><title>parity-release two</title><guid>parity-2</guid><link>http://adapter:8000/none/2.torrent</link></item>
</channel></rss>
"""
PATHS = {"/health": lambda headers: {"rules": len(rules(headers))}, "/rules": rules}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        if self.path == "/feed.xml":
            self.send_response(200)
            self.send_header("Content-Type", "application/rss+xml")
            self.end_headers()
            self.wfile.write(FEED.encode())
            return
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
