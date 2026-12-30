"""Three articles for Shiori to save, and the probes' view of its bookmarks as plain JSON.

Shiori wants a session from a sign-in, which a probe (one GET) cannot get. GET /tides, /piers, /lights (web pages), /bookmarks, /health."""

import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SESSION = {}
TEXTS = {
    "/tides": ("Tides of the harbour", "The water in the harbour rises and falls twice a day. At spring tide the old quay stands dry for an hour, "
                                       "and the boats at the inner wall rest on the mud until the water is back."),
    "/piers": ("The three piers", "The north pier is for the fishing boats, the middle one for the ferry, and the south pier belongs to the "
                                  "sailing club, which repaired its planks last spring."),
    "/lights": ("Lights at night", "A green light marks the right side of the entrance and a red one the left. Both can be seen from four miles "
                                   "out when the air is clear."),
}


def page(title, text):
    parts = "".join(f"<p>{text} This is part {n} of the walk along the water.</p>" for n in range(1, 7))
    return f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{title}</title></head><body><article><h1>{title}</h1>{parts}</article></body></html>"


def ask(path, body=None):
    request = urllib.request.Request("http://shiori:8080" + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **SESSION})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return json.loads(reply.read())


def sign_in():
    message = ask("/api/v1/auth/login", {"username": os.environ["SHIORI_USER"], "password": os.environ["SHIORI_PASSWORD"],
                                         "remember_me": True})["message"]
    SESSION.update({"X-Session-Id": message["session"], "Authorization": f"Bearer {message['token']}"})


def bookmarks():
    if not SESSION:
        sign_in()
    try:
        listed = ask("/api/bookmarks")["bookmarks"] or []
    except urllib.error.HTTPError:
        SESSION.clear()
        sign_in()
        listed = ask("/api/bookmarks")["bookmarks"] or []
    return [{"url": item["url"], "title": item["title"], "public": item["public"], "has_content": item["hasContent"]} for item in listed]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        path, kind = self.path.split("?")[0], "application/json"
        try:
            if path in TEXTS:
                status, data, kind = 200, page(*TEXTS[path]).encode(), "text/html; charset=utf-8"
            elif path == "/health":  # Shiori has no account of the test yet when it is asked for the first time
                status, data = 200, b'{"ok": true}'
            elif path == "/bookmarks":
                status, data = 200, json.dumps(bookmarks()).encode()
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
