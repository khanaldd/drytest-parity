"""The probes' view of the lespas-40 server: the pictures the account stores, and the pictures that another folder's took the place of.

GET /pictures     every stored picture: folder, name, size. Nextcloud lists files over WebDAV only (PROPFIND, an XML answer).
GET /overwritten  every picture that was once stored in a folder F and is now nowhere in the account, while F holds a picture that was
                  in the hidden folder .F before: folder, name, size, and the folder the other picture came from.
Pictures are told apart by their content, so a new name or a new folder does not make a picture another one. The adapter looks at the
account every few seconds and remembers what it saw; it forgets everything when the server is reset."""

import base64
import hashlib
import json
import os
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOOK_EVERY_S = 4
ASK = b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:getcontenttype/><d:getcontentlength/><d:getetag/></d:prop></d:propfind>'
D = "{DAV:}"


def hidden(folder):
    """a/Trip -> a/.Trip"""
    above, _, name = folder.rpartition("/")
    return f"{above}/.{name}" if above else f".{name}"


class History:
    """What was seen: for each picture (by its content) the folders it was in, with its name and size there."""

    def __init__(self):
        self.seen = {}
        self.now = []

    def add(self, pictures):
        """`pictures`: one complete look at the account, a list of {content, folder, name, size}."""
        for one in pictures:
            self.seen.setdefault(one["content"], {})[one["folder"]] = one
        self.now = pictures

    def pictures(self):
        rows = [{key: one[key] for key in ("folder", "name", "size")} for one in self.now]
        return sorted(rows, key=lambda row: (row["folder"], row["name"]))

    def overwritten(self):
        stored = {one["content"] for one in self.now}
        rows = []
        for content, places in self.seen.items():
            if content in stored:
                continue
            for folder, lost in places.items():
                if any(one["folder"] == folder and hidden(folder) in self.seen[one["content"]] for one in self.now):
                    rows.append({"folder": folder, "name": lost["name"], "size": lost["size"], "replaced_from": hidden(folder)})
        return sorted(rows, key=lambda row: (row["folder"], row["name"]))


class Account:
    def __init__(self, base, user, password):
        self.base, self.home = base.rstrip("/"), f"/remote.php/dav/files/{user}/"
        self.sign_in = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
        self.contents = {}  # (address, etag) -> the content's checksum, so that a picture is read once only

    def call(self, method, address, body=None, **headers):
        request = urllib.request.Request(self.base + address, body, {"Authorization": self.sign_in, **headers}, method=method)
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.read()

    def look(self):
        answer = ET.fromstring(self.call("PROPFIND", self.home, ASK, **{"Depth": "infinity", "Content-Type": "text/xml"}))
        found = []
        for entry in answer.iter(D + "response"):
            size = int(entry.findtext(f".//{D}getcontentlength") or 0)
            if not (entry.findtext(f".//{D}getcontenttype") or "").startswith("image/") or not size:
                continue
            address = entry.findtext(D + "href") or ""
            key = (address, entry.findtext(f".//{D}getetag"))
            if key not in self.contents:
                self.contents[key] = hashlib.sha256(self.call("GET", address)).hexdigest()
            folder, _, name = urllib.parse.unquote(address).removeprefix(self.home).rpartition("/")
            found.append({"content": self.contents[key], "folder": folder, "name": name, "size": size})
        return found


class Watch:
    def __init__(self, account):
        self.account, self.history, self.lock = account, History(), threading.Lock()

    def fresh(self, view):
        with self.lock:
            self.history.add(self.account.look())
            return getattr(self.history, view)()

    def run(self):
        while True:
            try:
                self.fresh("pictures")
            except Exception:  # the server is still starting, or a folder was renamed during the look: the next look counts
                pass
            time.sleep(LOOK_EVERY_S)


def handler(watch):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            try:
                if self.path == "/health":
                    status, answer = 200, {"ok": True}
                elif self.path in ("/pictures", "/overwritten"):
                    status, answer = 200, watch.fresh(self.path[1:])
                else:
                    status, answer = 404, {"error": "unknown path"}
            except Exception as error:  # a server that is still starting, or did not answer
                status, answer = 502, {"error": f"{type(error).__name__}: {error}"[:300]}
            data = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler


if __name__ == "__main__":
    watching = Watch(Account(os.environ["NEXTCLOUD_URL"], os.environ["NEXTCLOUD_USER"], os.environ["NEXTCLOUD_PASSWORD"]))
    threading.Thread(target=watching.run, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8000), handler(watching)).serve_forever()
