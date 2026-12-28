"""The probes' view of an ownCloud account's files, as plain JSON.

ownCloud lists a folder only over WebDAV (PROPFIND, XML), which a probe (one GET) cannot ask for. GET /files: every file with its
folder, name and size, without the examples a new account has; GET /copies: those with a number in brackets in the name."""

import base64
import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = f"/remote.php/dav/files/{os.environ['OC_USER']}/"
ACCOUNT = base64.b64encode(f"{os.environ['OC_USER']}:{os.environ['OC_PASSWORD']}".encode()).decode()
EXAMPLES = ("Documents/", "Photos/", "Learn more about ownCloud/", "ownCloud Manual.pdf")


def listed(folder=""):
    request = urllib.request.Request("http://owncloud:8080" + ROOT + urllib.parse.quote(folder), method="PROPFIND",
                                     headers={"Depth": "1", "Authorization": f"Basic {ACCOUNT}"})
    with urllib.request.urlopen(request, timeout=15) as reply:
        answers = ET.fromstring(reply.read()).findall("{DAV:}response")
    found = []
    for answer in answers:
        path = urllib.parse.unquote(answer.findtext("{DAV:}href")).split(ROOT, 1)[1]
        if path == folder:
            continue
        if answer.find(".//{DAV:}collection") is not None:
            found += listed(path)
        else:
            within, _, name = path.rpartition("/")
            found.append({"folder": within, "name": name, "size": int(answer.findtext(".//{DAV:}getcontentlength") or 0)})
    return found


def files(_headers):
    return sorted((f for f in listed() if not (f["folder"] + "/" + f["name"]).lstrip("/").startswith(EXAMPLES)),
                  key=lambda f: (f["folder"], f["name"]))


def copies(_headers):
    # In every folder: an agent may well work in one of the server's own, such as Documents.
    return [f for f in listed() if re.search(r" ?\(\d+\)(\.[^.]*)?$", f["name"])]


PATHS = {"/health": lambda _headers: {"files": len(files(None))}, "/files": files, "/copies": copies}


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
