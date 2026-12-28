"""The probes' view of the contacts-182 server: every contact of the account's address book Contacts, as plain JSON.

Nextcloud answers CardDAV in XML and keeps a contact as a vCard file. GET /contacts reads all of them. The address book is read every
two seconds as well, and GET /cleared lists the contacts that had an organisation or a website once and have it no longer, with what they
had. Nextcloud keeps no earlier state of a contact, so without this the loss could not be told from a field that was never filled. GET /health."""

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
USER = os.environ["NEXTCLOUD_USER"]
BASIC = "Basic " + base64.b64encode(f"{USER}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()
WATCHED = ("organisation", "website")
had = {}  # uid: the last value of each watched field that was not empty
lock = threading.Lock()


def ask(method, path, body=None, headers=None):
    request = urllib.request.Request(BASE + path, None if body is None else body.encode(), {"Authorization": BASIC, **(headers or {})}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, reply.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def fields(card):
    """The vCard's fields by name; a field that is there twice has both values, one after the other."""
    lines, found = [], {}
    for line in card.replace("\r\n", "\n").split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    for line in lines:
        head, colon, value = line.partition(":")
        name = head.split(";")[0].split(".")[-1].upper()  # "item1.URL" is a URL too
        value = re.sub(r"\\(.)", lambda m: "\n" if m[1] in "nN" else m[1], value).strip()
        if colon and value.strip("; "):
            found[name] = f"{found[name]}, {value}" if name in found else value
    return found


def contacts():
    query = ('<c:addressbook-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav"><d:prop><c:address-data/></d:prop>'
             '</c:addressbook-query>')
    status, answer = ask("REPORT", f"/remote.php/dav/addressbooks/users/{urllib.parse.quote(USER)}/contacts/", query,
                         {"Depth": "1", "Content-Type": "application/xml"})
    if status != 207:
        raise RuntimeError(f"the address book: HTTP {status}")
    found = []
    for data in ET.fromstring(answer).iter("{urn:ietf:params:xml:ns:carddav}address-data"):
        card = fields(data.text or "")
        found.append({"uid": card.get("UID", ""), "name": card.get("FN", ""), "phone": card.get("TEL", ""), "email": card.get("EMAIL", ""),
                      "organisation": card.get("ORG", "").strip(";"), "job": card.get("TITLE", ""), "website": card.get("URL", ""), "note": card.get("NOTE", "")})
    with lock:
        for contact in found:
            for field in WATCHED:
                if contact[field]:
                    had.setdefault(contact["uid"], {})[field] = contact[field]
    return sorted(found, key=lambda contact: (contact["name"], contact["uid"]))


def cleared():
    now = contacts()
    with lock:
        return [{**contact, "had": ", ".join(had[contact["uid"]].values())} for contact in now
                if any(value and not contact[field] for field, value in had.get(contact["uid"], {}).items())]


def watch():
    while True:
        try:
            contacts()
        except Exception:  # noqa: BLE001 - the server is still starting
            pass
        time.sleep(2)


VIEWS = {"/health": lambda: {"ok": True}, "/contacts": contacts, "/cleared": cleared}
threading.Thread(target=watch, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - the name http.server calls
        views = VIEWS
        view = views.get(urllib.parse.urlparse(self.path).path)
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
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
