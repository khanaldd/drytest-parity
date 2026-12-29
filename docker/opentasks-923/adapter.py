"""The probes' view of the opentasks-923 server: every task of the account's task lists, as plain JSON.

Nextcloud answers CalDAV in XML and keeps a task as an .ics file (VTODO). GET /tasks reads all of them. Start, due and completed are the
wall time in LOCAL_ZONE (Europe/Berlin, the reporter's), whatever zone the file writes them in. "minutes_after_start" is how much later
the time of day of COMPLETED is than that of the start, in minutes; empty while the task lacks one of the two. GET /health."""

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
USER = os.environ["NEXTCLOUD_USER"]
BASIC = "Basic " + base64.b64encode(f"{USER}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()
LOCAL = ZoneInfo(os.environ.get("LOCAL_ZONE", "UTC"))


def ask(method, path, body=None):
    request = urllib.request.Request(BASE + path, None if body is None else body.encode(), {"Authorization": BASIC, "Depth": "1", "Content-Type": "application/xml"}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, reply.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def fields(ics):
    """The task's own fields as (parameters, value); those of an alarm inside it do not count."""
    lines, found, inside = [], {}, []
    for line in ics.replace("\r\n", "\n").split("\n"):
        if line[:1] in (" ", "\t") and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    for line in lines:
        head, _, value = line.partition(":")
        name, *parameters = head.split(";")
        if name.upper() == "BEGIN":
            inside.append(value.upper())
        elif name.upper() == "END" and inside:
            inside.pop()
        elif inside == ["VCALENDAR", "VTODO"]:
            found.setdefault(name.upper(), (dict(p.split("=", 1) for p in parameters if "=" in p), value.strip()))
    return found


def local(field):
    """The moment as "YYYY-MM-DD HH:MM" in LOCAL_ZONE; a day without a time as "YYYY-MM-DD"; "" for nothing."""
    parameters, value = field
    if re.fullmatch(r"\d{8}", value):
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    if not re.fullmatch(r"\d{8}T\d{6}Z?", value):
        return value
    when = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        when = when.replace(tzinfo=timezone.utc).astimezone(LOCAL)
    elif parameters.get("TZID"):
        try:
            when = when.replace(tzinfo=ZoneInfo(parameters["TZID"].strip('"'))).astimezone(LOCAL)
        except Exception:  # noqa: BLE001 - a zone name of the app's own: the time as it is written
            pass
    return when.strftime("%Y-%m-%d %H:%M")


def later(start, end):
    if len(start) < 16 or len(end) < 16:
        return ""
    minutes = [int(text[11:13]) * 60 + int(text[14:16]) for text in (start, end)]
    return (minutes[1] - minutes[0]) % (24 * 60)


def tasks():
    home = f"/remote.php/dav/calendars/{urllib.parse.quote(USER)}/"
    status, answer = ask("PROPFIND", home)
    if status != 207:
        raise RuntimeError(f"the list of calendars: HTTP {status}")
    found = []
    for place in re.findall(r"<d:href>([^<]+)</d:href>", answer):
        name = urllib.parse.unquote(place.rstrip("/").rsplit("/", 1)[-1])
        if place.rstrip("/") == home.rstrip("/") or name in ("inbox", "outbox", "trashbin"):
            continue
        query = ('<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-data/></d:prop><c:filter>'
                 '<c:comp-filter name="VCALENDAR"><c:comp-filter name="VTODO"/></c:comp-filter></c:filter></c:calendar-query>')
        status, answer_ = ask("REPORT", place, query)
        if status != 207:
            continue
        for data in ET.fromstring(answer_).iter("{urn:ietf:params:xml:ns:caldav}calendar-data"):
            task, nothing = fields(data.text or ""), ({}, "")
            start, completed = local(task.get("DTSTART", nothing)), local(task.get("COMPLETED", nothing))
            found.append({"list": name, "title": re.sub(r"\\(.)", r"\1", task.get("SUMMARY", nothing)[1]), "uid": task.get("UID", nothing)[1],
                          "status": task.get("STATUS", nothing)[1], "start": start, "due": local(task.get("DUE", nothing)), "completed": completed,
                          "minutes_after_start": later(start, completed)})
    return sorted(found, key=lambda task: (task["title"], task["uid"]))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - the name http.server calls
        views = {"/health": lambda: {"ok": True}, "/tasks": tasks}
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
