"""The probes' view of the public links of an ownCloud account, as plain JSON, with the password that opens each of them.

ownCloud keeps only a hash of a link's password, so the adapter opens the link's page as a visitor would and tries the two passwords of
the report, each whole and as the report says the server takes it. GET /links: the file, whether the link has a password, and the one that
opens it: "" without one, "another one" when none of the four does. The answer is kept until the stored hash changes. GET /health."""

import base64
import html
import http.cookiejar
import json
import os
import re
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ.get("OC_URL", "http://owncloud")
ACCOUNT = base64.b64encode(f"{os.environ['OC_USER']}:{os.environ['OC_PASSWORD']}".encode()).decode()
PASSWORDS = ("Hello&World", "Hello", "Hello%20World", "Hello World")
PUBLIC_LINK = 3  # ownCloud's number for this kind of share
OPENED = {}  # (the link's token, the stored hash) -> the password that opened it
LOCK = threading.Lock()


def shares():
    request = urllib.request.Request(BASE + "/ocs/v1.php/apps/files_sharing/api/v1/shares?format=json",
                                     headers={"Authorization": f"Basic {ACCOUNT}", "OCS-APIRequest": "true"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        answer = json.loads(reply.read())["ocs"]
    if answer["meta"]["statuscode"] != 100:
        raise ValueError(f"ownCloud answered {answer['meta']}")
    return answer["data"] or []


def opens(token, password):
    """Whether this password opens the link: the page to enter it then leads on to the file, otherwise it asks again."""
    visitor = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    page = f"{BASE}/index.php/s/{token}/authenticate"
    with visitor.open(page, timeout=20) as reply:
        found = re.search(r'name="requesttoken"\s+value="([^"]*)"', reply.read().decode("utf-8", "replace"))
    if not found:
        raise ValueError("ownCloud's page for the link's password has no form")
    form = urllib.parse.urlencode({"requesttoken": html.unescape(found[1]), "password": password}).encode()
    with visitor.open(page, form, timeout=20) as reply:
        return not urllib.parse.urlsplit(reply.geturl()).path.endswith("/authenticate")


def links():
    with LOCK:
        listed = []
        for share in shares():
            if int(share["share_type"]) != PUBLIC_LINK:
                continue
            stored, password = share.get("share_with") or "", ""
            if stored:
                key = (share["token"], stored)
                if key not in OPENED:
                    OPENED[key] = next((word for word in PASSWORDS if opens(share["token"], word)), "another one")
                password = OPENED[key]
            listed.append({"file": share["path"].rpartition("/")[2], "protected": bool(stored), "password": password})
        return sorted(listed, key=lambda link: link["file"])


PATHS = {"/health": lambda: {"shares": len(shares())}, "/links": links}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        try:
            read = PATHS.get(self.path.split("?")[0])
            status, body = (200, read()) if read else (404, {"error": "unknown path"})
        except Exception as exc:  # noqa: BLE001 - the server is not ready or answered an error
            status, body = 502, {"error": f"{type(exc).__name__}: {exc}"[:300]}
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
