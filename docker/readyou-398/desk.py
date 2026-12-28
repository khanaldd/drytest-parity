"""The feed of the test and the probes' view of FreshRSS.

GET /feed.xml: Harbour News, seven articles from two hours to twelve days old, counted from the first start of this server.
GET /entries: title, status (read or unread) and age in whole days of every article FreshRSS holds, read through its Fever API.
GET /fresh-read: those that came out within the last day and are read all the same. GET /health: how many articles there are."""

import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ARTICLES = [
    ("Harbour lights switched back on", 2, "The lamps on the north pier burn again after the repair of the cable."),
    ("Ferry timetable for the holidays", 5, "The last boat leaves at six in the evening until the new year."),
    ("New bakery on Mill Road", 9, "Fresh bread from seven in the morning, closed on Mondays."),
    ("Library stays open on Sunday", 2 * 24 + 6, "The reading room can be used from ten to four."),
    ("Bridge repair takes two weeks", 4 * 24 + 6, "Cars go round by the station; the footpath stays open."),
    ("Old mill opens its doors", 8 * 24 + 6, "Visitors can see the wheel turn every hour."),
    ("Choir looks for new voices", 12 * 24 + 6, "Rehearsals are on Thursdays in the school hall."),
]
KEY = hashlib.md5(f"{os.environ['FRESHRSS_USER']}:{os.environ['FRESHRSS_PASSWORD']}".encode()).hexdigest()
START = Path("/data/start")
if not START.is_file():
    START.write_text(str(int(time.time())), encoding="utf-8")
STARTED = int(START.read_text(encoding="utf-8"))


def feed():
    items = "".join(
        f"<item><title>{title}</title><link>http://harbour-news.example/{number}</link><guid isPermaLink='false'>harbour-{number}</guid>"
        f"<pubDate>{formatdate(STARTED - hours * 3600)}</pubDate><description>{text}</description></item>"
        for number, (title, hours, text) in enumerate(ARTICLES, 1))
    return ("<?xml version='1.0' encoding='UTF-8'?><rss version='2.0'><channel><title>Harbour News</title>"
            f"<link>http://harbour-news.example/</link><description>News from the harbour</description>{items}</channel></rss>")


def entries():
    request = urllib.request.Request("http://freshrss/api/fever.php?api&items", data=urllib.parse.urlencode({"api_key": KEY}).encode())
    with urllib.request.urlopen(request, timeout=10) as reply:
        answer = json.loads(reply.read())
    if not answer.get("auth"):
        raise RuntimeError("the Fever API does not take the test's account")
    now = time.time()
    return [{"title": item["title"], "status": "read" if item["is_read"] else "unread",
             "days_old": int((now - int(item["created_on_time"])) // 86400)} for item in answer.get("items") or []]


PATHS = {"/health": lambda: {"entries": len(entries())}, "/entries": entries,
         "/fresh-read": lambda: [item for item in entries() if item["days_old"] == 0 and item["status"] == "read"]}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        path, kind = self.path.split("?")[0], "application/json"
        try:
            if path == "/feed.xml":
                status, data, kind = 200, feed().encode(), "application/rss+xml; charset=utf-8"
            elif path in PATHS:
                status, data = 200, json.dumps(PATHS[path]()).encode()
            else:
                status, data = 404, b'{"error": "unknown path"}'
        except Exception as exc:  # noqa: BLE001 - the server is not ready or answered an error
            status, data = 502, json.dumps({"error": str(exc)}).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
