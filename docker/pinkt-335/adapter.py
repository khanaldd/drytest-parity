"""The probes' view of linkding's bookmarks, as plain JSON, with what happened to each since the last look.

The app's request to mark a bookmark as read leaves the field out, so the server stores the bookmark again as it was: its
date_modified changes and unread stays true. GET /bookmarks counts that for every bookmark ("stored_again_still_unread");
a bookmark that only now became unread does not count. The caller's API token is passed on. GET /health."""

import json
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SEEN = {}  # a bookmark's id: when it was last stored, and whether it was unread
AGAIN = {}


def bookmarks(headers):
    request = urllib.request.Request("http://linkding:9090/api/bookmarks/?limit=100",
                                     headers={"Authorization": headers.get("Authorization", ""), "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        found = json.loads(reply.read())["results"]
    listed = []
    for item in found:
        key, stored, unread = item["id"], item["date_modified"], bool(item["unread"])
        before = SEEN.get(key)
        if before and before[0] != stored and before[1] and unread:
            AGAIN[key] = AGAIN.get(key, 0) + 1
        SEEN[key] = (stored, unread)
        listed.append({"title": item["title"], "url": item["url"], "unread": unread, "stored_again_still_unread": AGAIN.get(key, 0)})
    return sorted(listed, key=lambda item: item["title"])


def health(_headers):
    with urllib.request.urlopen("http://linkding:9090/health", timeout=10) as reply:
        return {"ok": reply.status == 200}


PATHS = {"/health": health, "/bookmarks": bookmarks}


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
