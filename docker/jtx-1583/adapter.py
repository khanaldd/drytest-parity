"""The probes' view of the jtx-1583 server: every task of the account's task lists, as plain JSON.

Nextcloud answers CalDAV in XML and keeps a task as an .ics file (VTODO). GET /tasks reads all of them; a task's parent is in its
RELATED-TO line. GET /copies lists the tasks without a parent that have the title of a task with one: copies that lost it. An app may
put a word such as "Copy" to the title, so a title that only grew counts too; a task that is a parent itself does not. GET /health."""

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


def ask(method, path, body=None, headers=None):
    request = urllib.request.Request(BASE + path, None if body is None else body.encode(), {"Authorization": BASIC, **(headers or {})}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, reply.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def parent_of(line_head, value):
    """RELATED-TO names the parent unless it says otherwise (RFC 5545)."""
    kind = re.search(r"RELTYPE=([^;:]+)", line_head, re.I)
    return value.strip() if not kind or kind[1].strip('"').upper() == "PARENT" else ""


def fields(ics):
    """The task's own fields; those of an alarm inside it do not count."""
    lines, found, inside = [], {}, []
    for line in ics.replace("\r\n", "\n").split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    for line in lines:
        head, _, value = line.partition(":")
        name = head.split(";")[0].upper()
        if name == "BEGIN":
            inside.append(value.upper())
        elif name == "END" and inside:
            inside.pop()
        elif inside == ["VCALENDAR", "VTODO"]:
            if name == "RELATED-TO":
                value = parent_of(head, value)
                if not value:
                    continue
            found.setdefault(name, value)
    return found


def tasks():
    home = f"/remote.php/dav/calendars/{urllib.parse.quote(USER)}/"
    status, answer = ask("PROPFIND", home, headers={"Depth": "1"})
    if status != 207:
        raise RuntimeError(f"the list of calendars: HTTP {status}")
    found = []
    for place in re.findall(r"<d:href>([^<]+)</d:href>", answer):
        name = urllib.parse.unquote(place.rstrip("/").rsplit("/", 1)[-1])
        if place.rstrip("/") == home.rstrip("/") or name in ("inbox", "outbox", "trashbin"):
            continue
        query = ('<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-data/></d:prop><c:filter>'
                 '<c:comp-filter name="VCALENDAR"><c:comp-filter name="VTODO"/></c:comp-filter></c:filter></c:calendar-query>')
        status, answer_ = ask("REPORT", place, query, {"Depth": "1", "Content-Type": "application/xml"})
        if status != 207:
            continue
        for data in ET.fromstring(answer_).iter("{urn:ietf:params:xml:ns:caldav}calendar-data"):
            task = fields(data.text or "")
            found.append({"list": name, "title": task.get("SUMMARY", ""), "created": task.get("CREATED", ""), "uid": task.get("UID", ""),
                          "status": task.get("STATUS", ""), "description": task.get("DESCRIPTION", ""), "due": task.get("DUE", ""),
                          "priority": task.get("PRIORITY", ""), "parent_uid": task.get("RELATED-TO", "")})
    titles = {task["uid"]: task["title"] for task in found}
    parents = {task["parent_uid"] for task in found if task["parent_uid"]}
    for task in found:
        task["has_parent"] = bool(task["parent_uid"])
        task["is_parent"] = task["uid"] in parents
        task["parent"] = titles.get(task.pop("parent_uid"), "")
    return sorted(found, key=lambda task: (task["title"], task["description"], task["uid"]))


def copies():
    every = tasks()
    linked = {task["title"].strip().casefold() for task in every if task["has_parent"] and task["title"].strip()}
    return [task for task in every if not task["has_parent"] and not task["is_parent"] and any(title in task["title"].casefold() for title in linked)]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        views = {"/health": lambda: {"ok": True}, "/tasks": tasks, "/copies": copies}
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
