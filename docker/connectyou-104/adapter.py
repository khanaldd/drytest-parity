"""The probes' view of the connectyou-104 server: the contacts of the account's address books, as plain JSON.

Nextcloud answers CardDAV in XML and keeps a contact as a vCard file. GET /contacts reads all of them, GET /added those that were not there
when the server was made (SEEDED names the one that was). GET /health."""

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
USER = os.environ["NEXTCLOUD_USER"]
BASIC = "Basic " + base64.b64encode(f"{USER}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()
SEEDED = os.environ["SEEDED_UID"]
D, CARD = "{DAV:}", "{urn:ietf:params:xml:ns:carddav}"


def ask(method, path, body):
    request = urllib.request.Request(BASE + path, body.encode(), {"Authorization": BASIC, "Depth": "1", "Content-Type": "application/xml"}, method=method)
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
    """Of every address book a person can write to: Nextcloud's own lists of accounts and of recent contacts do not count."""
    status, answer = ask("PROPFIND", f"/remote.php/dav/addressbooks/users/{urllib.parse.quote(USER)}/",
                         '<d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/></d:prop></d:propfind>')
    if status != 207:
        raise RuntimeError(f"the list of address books: HTTP {status}")
    query = ('<c:addressbook-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav"><d:prop><c:address-data/></d:prop>'
             '</c:addressbook-query>')
    found = []
    for response in ET.fromstring(answer).iter(D + "response"):
        place = response.findtext(D + "href", "")
        book = urllib.parse.unquote(place.rstrip("/").rsplit("/", 1)[-1])
        if response.find(f".//{D}resourcetype/{CARD}addressbook") is None or book.startswith("z-"):
            continue
        status, answer_ = ask("REPORT", place, query)
        if status != 207:
            raise RuntimeError(f"the address book {book}: HTTP {status}")
        for data in ET.fromstring(answer_).iter(CARD + "address-data"):
            card = fields(data.text or "")
            found.append({"book": book, "uid": card.get("UID", ""), "name": card.get("FN", ""), "phone": card.get("TEL", ""), "email": card.get("EMAIL", ""),
                          "address": card.get("ADR", "").strip("; "), "note": card.get("NOTE", "")})
    return sorted(found, key=lambda contact: (contact["name"], contact["uid"]))


def added():
    return [contact for contact in contacts() if contact["uid"] != SEEDED]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - the name http.server calls
        views = {"/health": lambda: {"ok": True}, "/contacts": contacts, "/added": added}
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
