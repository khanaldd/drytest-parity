"""The probes' view of the seadroid-901 server: the share links, and which of them were taken away for another one.

Seafile lists only the links that work (GET /api/v2.1/share-links/). They are read every two seconds and at every question, and each
link is remembered by a hash of its token; no token is ever answered or written down. GET /links: one entry for each file or folder that
has a link, with the number of its links and whether one has a password. GET /replaced: the files and folders whose earlier link is gone
while a link that is not one of the earlier ones works. A link that was only removed does not count. The memory starts empty with the
container. The probes' key comes with each request. GET /health."""

import hashlib
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["SEAFILE_URL"].rstrip("/")
key = {"value": ""}
seen = {}  # (library, path): {the link's hash: the number of the reading that saw it first}
readings = {"count": 0}
lock = threading.Lock()


def read():
    """The links by library and path. One reading at a time, so that an older answer is never taken for a newer one."""
    with lock:
        request = urllib.request.Request(BASE + "/api/v2.1/share-links/", headers={"Authorization": key["value"], "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=20) as reply:
            listed = json.loads(reply.read())
        if not isinstance(listed, list):
            raise ValueError("the share links are no list")
        readings["count"] += 1
        now = {}
        for link in listed:
            place = (link["repo_id"], link["path"])
            now.setdefault(place, {})[hashlib.sha256(link["token"].encode()).hexdigest()] = bool(link.get("password"))
        for place, links in now.items():
            for mark in links:
                seen.setdefault(place, {}).setdefault(mark, readings["count"])
        return now


def links():
    return [{"path": place[1], "links": len(found), "password": any(found.values())} for place, found in sorted(read().items())]


def replaced():
    found = []
    for place, current in sorted(read().items()):
        with lock:
            first = dict(seen[place])
        gone = [mark for mark in first if mark not in current]
        if gone and max(first[mark] for mark in current) > min(first[mark] for mark in gone):
            found.append({"path": place[1], "links": len(current), "gone": len(gone)})
    return found


def watch():
    while True:
        try:
            if key["value"]:
                read()
        except Exception:  # noqa: BLE001 - the server is still starting, or did not answer
            pass
        time.sleep(2)


VIEWS = {"/health": lambda: {"ok": True}, "/links": links, "/replaced": replaced}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - the name http.server calls
        key["value"] = self.headers.get("Authorization") or key["value"]
        view = VIEWS.get(urllib.parse.urlparse(self.path).path)
        try:
            status, answer = (200, view()) if view else (404, {"error": "unknown path"})
        except Exception as error:  # noqa: BLE001 - a server that is still starting, or did not answer
            status, answer = 502, {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    threading.Thread(target=watch, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
