"""The probes' view of the komelia-105 server: every book with its stored reading progress and the pages that were sent to a reader.

Komga's API says which page is stored for a book, not which pages somebody looked at: a book that was opened and one that was never
opened look the same when no progress is stored. Komga's log of answered requests (compose.yml) has the pages. GET /books gives for each book
  name, finished (true or false), page (the stored page, null without progress), fetched_to (the last page that was sent, 0 for none).
Covers and small previews have other addresses (.../thumbnail) and do not count. The caller's sign-in is passed on to Komga."""

import json
import os
import re
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = re.compile(r"^GET \S*/api/v1/books/([^/\s]+)/pages/(\d+)(?:/raw)? (?:200|304)$")


def fetched_to(lines):
    """Book id -> the highest page number among the answered requests for a page."""
    last = {}
    for line in lines:
        found = PAGE.match(line.strip())
        if found:
            book, page = found.group(1), int(found.group(2))
            last[book] = max(page, last.get(book, 0))
    return last


def view(content, last):
    rows = []
    for book in content:
        progress = book.get("readProgress") or {}
        rows.append({"name": book["name"], "finished": bool(progress.get("completed")), "page": progress.get("page"),
                     "fetched_to": last.get(book["id"], 0)})
    return sorted(rows, key=lambda row: row["name"])


def log_lines():
    files = sorted(path for path in Path(os.environ["ACCESS_LOG"]).glob("*") if path.is_file())
    if not files:
        raise RuntimeError("Komga writes no log of its requests")
    for path in files:
        yield from path.read_text(encoding="utf-8", errors="replace").splitlines()


def books(sign_in):
    request = urllib.request.Request(os.environ["KOMGA_URL"].rstrip("/") + "/api/v1/books?size=100",
                                     headers={"Authorization": sign_in, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        content = json.loads(reply.read())["content"]
    return view(content, fetched_to(log_lines()))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        try:
            if self.path == "/health":
                status, answer = 200, {"ok": True}
            elif self.path == "/books":
                status, answer = 200, books(self.headers.get("Authorization") or "")
            else:
                status, answer = 404, {"error": "unknown path"}
        except urllib.error.HTTPError as error:
            status, answer = error.code, {"error": f"Komga answered {error.code}"}
        except Exception as error:  # a server that is still starting, or did not answer
            status, answer = 502, {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
