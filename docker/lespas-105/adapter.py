"""The probes' view of the lespas-105 server: every picture the account stores, as one plain list.

Nextcloud lists files over WebDAV only (PROPFIND, an XML answer). GET /pictures gives folder, name and size of each picture.
GET /health."""

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
USER = os.environ["NEXTCLOUD_USER"]
BASIC = "Basic " + base64.b64encode(f"{USER}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()
HOME = f"/remote.php/dav/files/{USER}/"
ASK = b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:getcontenttype/><d:getcontentlength/></d:prop></d:propfind>'
D = "{DAV:}"


def pictures():
    request = urllib.request.Request(BASE + HOME, ASK, {"Authorization": BASIC, "Depth": "infinity", "Content-Type": "text/xml"},
                                     method="PROPFIND")
    with urllib.request.urlopen(request, timeout=30) as reply:
        answer = ET.fromstring(reply.read())
    found = []
    for entry in answer.iter(D + "response"):
        kind = entry.findtext(f".//{D}getcontenttype") or ""
        if kind.startswith("image/"):
            folder, _, name = urllib.parse.unquote(entry.findtext(D + "href") or "").removeprefix(HOME).rpartition("/")
            found.append({"folder": folder, "name": name, "size": int(entry.findtext(f".//{D}getcontentlength") or 0)})
    return sorted(found, key=lambda one: (one["folder"], one["name"]))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        views = {"/health": lambda: {"ok": True}, "/pictures": pictures}
        view = views.get(urllib.parse.urlparse(self.path).path)
        try:
            status, answer = (200, view()) if view else (404, {"error": "unknown path"})
        except Exception as error:  # a server that is still starting, or did not answer
            status, answer = 502, {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
