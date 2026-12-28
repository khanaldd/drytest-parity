"""The probes' view of one CalDAV user's calendars, as plain JSON (GET /events?tag=<run tag>, GET /health).

As docker/kashcal-292/adapter.py: it lists the calendars with PROPFIND, exports each as jCal and answers one list of
events (calendar, summary, start and end as local wall time in LOCAL_ZONE, the repetition rule's freq, byday and
until as stored). One addition: on the phone the event reaches the server only when the sync adapter (DAVx5) uploads
it, which Android starts up to about 30 seconds after the change. So when the request names the run's tag and no
event holds it yet, the answer waits up to WAIT_S seconds for one (the tool reads with a 15-second timeout)."""

import base64
import json
import os
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

HOST = os.environ["DAV_HOST"]
USER = os.environ["DAV_USER"]
AUTH = "Basic " + base64.b64encode((USER + ":" + os.environ["DAV_PASSWORD"]).encode()).decode()
ZONE = ZoneInfo(os.environ.get("LOCAL_ZONE", "UTC"))
WAIT_S = float(os.environ.get("WAIT_S", "10"))
NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav"}
FIND = (b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:displayname/><d:resourcetype/></d:prop>'
        b"</d:propfind>")


def call(method, url, body=None, headers=None):
    request = urllib.request.Request(url, data=body, method=method, headers={"Authorization": AUTH, **(headers or {})})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return reply.read()


def calendars():
    tree = ET.fromstring(call("PROPFIND", HOST + "/remote.php/dav/calendars/" + USER + "/", FIND,
                              {"Depth": "1", "Content-Type": "application/xml"}))
    found = []
    for response in tree.findall("d:response", NS):
        if response.find(".//d:resourcetype/c:calendar", NS) is None:
            continue
        found.append((response.findtext("d:href", "", NS), response.findtext(".//d:displayname", "", NS)))
    return found


def prop(component, name):
    for item in component[1]:
        if item[0] == name:
            return item
    return None


def text(component, name):
    item = prop(component, name)
    return None if item is None else item[3]


def local(item):
    if item is None:
        return None
    params, kind, value = item[1], item[2], item[3]
    if kind != "date-time":
        return value
    try:
        if value.endswith("Z"):
            moment = datetime.fromisoformat(value[:-1]).replace(tzinfo=timezone.utc)
        elif "tzid" in params:
            moment = datetime.fromisoformat(value).replace(tzinfo=ZoneInfo(params["tzid"]))
        else:
            return value + " (floating)"
        return moment.astimezone(ZONE).strftime("%Y-%m-%dT%H:%M")
    except Exception:  # noqa: BLE001 - an unknown zone name: keep what the server stored
        return value


def events():
    found = []
    for href, name in calendars():
        calendar = json.loads(call("GET", HOST + href + "?export&accept=jcal"))
        for component in calendar[2]:
            if component[0] != "vevent":
                continue
            recur = (prop(component, "rrule") or [None, None, None, {}])[3]
            recur = recur if isinstance(recur, dict) else {}
            found.append({"calendar": name, "summary": text(component, "summary"),
                          "description": text(component, "description"),
                          "start": local(prop(component, "dtstart")), "end": local(prop(component, "dtend")),
                          "rrule_freq": recur.get("freq"), "rrule_byday": recur.get("byday"),
                          "rrule_until": recur.get("until")})
    return found


def events_with(tag):
    deadline = time.monotonic() + WAIT_S
    while True:
        found = events()
        if not tag or any(tag in (event.get("summary") or "") for event in found) or time.monotonic() > deadline:
            return found
        time.sleep(1)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        try:
            url = urllib.parse.urlparse(self.path)
            if url.path == "/health":
                status, body = 200, {"ok": True}
            elif url.path == "/events":
                status, body = 200, events_with(urllib.parse.parse_qs(url.query).get("tag", [""])[0])
            else:
                status, body = 404, {"error": "unknown path"}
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
