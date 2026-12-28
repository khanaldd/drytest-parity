"""Lists, for the tool's probes, the account's link shares with their download limits: GET /shares (HTTP Basic), GET /health.

Nextcloud keeps the limit and the count of downloads in an add-on of its own (files_downloadlimit), one address per link. Read only."""
import base64
import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
BASIC = "Basic " + base64.b64encode(f"{os.environ['NEXTCLOUD_USER']}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()


def ask(path):
    request = urllib.request.Request(BASE + path, headers={"Authorization": BASIC, "OCS-APIRequest": "true", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.load(reply)["ocs"]["data"]


def shares():
    found = []
    for share in ask("/ocs/v2.php/apps/files_sharing/api/v1/shares"):
        if str(share["share_type"]) != "3":  # 3: a link
            continue
        limit = ask(f"/ocs/v2.php/apps/files_downloadlimit/api/v1/{share['token']}/limit") or {}
        found.append({"path": share["path"], "label": share.get("label") or "", "limit": limit.get("limit"), "downloaded": limit.get("count"),
                      "hide_download": bool(share.get("hide_download")), "expires": share.get("expiration") or "", "permissions": share["permissions"]})
    return found


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            return self.answer(200, {"ok": True})
        if self.headers.get("Authorization") != BASIC:
            return self.answer(401, {"error": "sign in"})
        if self.path.split("?")[0] != "/shares":
            return self.answer(404, {"error": "unknown path"})
        try:
            self.answer(200, shares())
        except (OSError, KeyError, ValueError) as exc:
            self.answer(502, {"error": f"{type(exc).__name__}: {exc}"})

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
