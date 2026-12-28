"""The probes' view of Miniflux's articles, as plain JSON.

GET /entries: title and status of every article, and "unread_again": the article is unread although its status was changed after it
came in. Miniflux writes the time of every change of the status (changed_at) and sets it to the article's first moment (created_at)
when it stores one, so an unread article with a later change was read and went back to unread (the report). GET /health."""

import base64
import json
import os
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ACCOUNT = base64.b64encode(f"{os.environ['MINIFLUX_USER']}:{os.environ['MINIFLUX_PASSWORD']}".encode()).decode()


def moment(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def entries(_headers):
    request = urllib.request.Request("http://miniflux:8080/v1/entries?limit=100", headers={"Authorization": "Basic " + ACCOUNT})
    with urllib.request.urlopen(request, timeout=10) as reply:
        listed = json.loads(reply.read())["entries"] or []
    return [{"title": item["title"], "status": item["status"],
             "unread_again": item["status"] == "unread" and (moment(item["changed_at"]) - moment(item["created_at"])).total_seconds() > 1}
            for item in listed]


PATHS = {"/health": lambda headers: {"entries": len(entries(headers))}, "/entries": entries}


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
