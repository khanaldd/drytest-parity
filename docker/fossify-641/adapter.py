"""CalDAV-to-JSON adapter for the fossify-641 server (Nextcloud Calendar).

The parity tool reads stored data through JSON APIs, but a CalDAV server
answers XML (PROPFIND / REPORT) and stores events as .ics files. This tiny
stdlib-only HTTP server runs next to Nextcloud in the same Compose project
and translates the few calls the tool needs into JSON:

  GET  /health                     -> {"ok": true}
  GET  /calendars                  -> [{"name", "displayname"}]
  POST /calendars {"name": "..."}  -> MKCALENDAR on the Nextcloud DAV endpoint
  DELETE /calendars/{name}         -> DELETE the calendar collection
  GET  /events?calendar={name}     -> the calendar's events as JSON objects:
       {"uid", "summary", "dtstart", "dtend", "rrule", "attendees",
        "status", "recurrence_id", "start_time", "start_date",
        "sequence", "last_modified"}
       - "attendees" is the attendee e-mail addresses joined with ", "
         in the order the .ics lists them.
       - "start_time"/"start_date" are the wall-clock time/date of DTSTART
         as written in the .ics (HH:MM / YYYY-MM-DD), so a journey can
         expect a time of day without knowing the run date.
       - "kept_original_time" is "yes" or "no" for an occurrence changed on its own: whether it still
         starts at the moment its RECURRENCE-ID names; "" for every other event.
       - one entry per VEVENT component: a recurring event with an edited
         occurrence yields two entries, the master (recurrence_id "")
         and the exception (recurrence_id set).

It talks to Nextcloud's DAV endpoint as the test account (CALDAV_USER /
CALDAV_PASSWORD from the Compose environment, the same account the recipe
makes). It ignores the Authorization header the tool sends; the DAV
credentials come from the environment, never from a request. No secret is
ever logged.

Written from scratch for this entry: the adapter the brief names
(docker/kashcal-292/adapter.py) does not exist in the repository (no such
folder on main or on branch crawl-2026-12-08), so there was nothing to
copy. Its endpoints are defined by this entry's service.toml probes and
[[prepare]] / [[cleanup]] calls. NOT RUN (repo-only mode).
"""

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

BASE = os.environ.get("CALDAV_BASE_URL", "http://nextcloud:80").rstrip("/")
USER = os.environ.get("CALDAV_USER", "tester")
PASSWORD = os.environ.get("CALDAV_PASSWORD", "")
PORT = int(os.environ.get("ADAPTER_PORT", "8000"))

NS = {"D": "DAV:", "C": "urn:ietf:params:xml:ns:caldav"}


def _dav(method, path, body=None, content_type="application/xml; charset=utf-8"):
    url = BASE + path
    data = body.encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", content_type)
    req.add_header("Depth", "1")
    mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    mgr.add_password(None, BASE, USER, PASSWORD)
    opener = urllib.request.build_opener(urllib.request.HTTPBasicAuthHandler(mgr))
    try:
        with opener.open(req, timeout=60) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _cal_url(name):
    return "/remote.php/dav/calendars/%s/%s/" % (
        urllib.parse.quote(USER), urllib.parse.quote(name))


def _unfold(text):
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith((" ", "\t")) and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def _moment(value, tzid):
    """A DTSTART or RECURRENCE-ID as a moment, whatever zone each is written in. None for a date without a time."""
    m = re.fullmatch(r"(\d{8}T\d{6})(Z?)", value)
    if not m:
        return None
    when = datetime.strptime(m.group(1), "%Y%m%dT%H%M%S")
    return when.replace(tzinfo=timezone.utc if m.group(2) or not tzid else ZoneInfo(tzid)).astimezone(timezone.utc)


def _parse_ics(text):
    """One .ics file -> a list of VEVENT dicts (raw values, no guessing)."""
    events, cur = [], None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {"attendees": []}
        elif line == "END:VEVENT":
            if cur:
                events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            head, value = line.split(":", 1)
            parts = head.split(";")
            name = parts[0]
            params = {}
            for p in parts[1:]:
                if "=" in p:
                    k, v = p.split("=", 1)
                    params[k] = v
            if name == "ATTENDEE":
                mail = value.replace("mailto:", "")
                cur["attendees"].append(mail)
            elif name in ("UID", "SUMMARY", "DTSTART", "DTEND", "RRULE",
                          "STATUS", "RECURRENCE-ID", "SEQUENCE",
                          "LAST-MODIFIED", "CREATED"):
                key = name.lower().replace("-", "_")
                cur[key] = value
                if name == "DTSTART":
                    cur["dtstart_tzid"] = params.get("TZID", "")
                elif name == "RECURRENCE-ID":
                    cur["recurrence_id_tzid"] = params.get("TZID", "")
    for ev in events:
        ev["attendees"] = ", ".join(ev.get("attendees", []))
        dt = ev.get("dtstart", "")
        m = re.search(r"T(\d{2})(\d{2})", dt)
        ev["start_time"] = "%s:%s" % (m.group(1), m.group(2)) if m else ""
        m2 = re.match(r"(\d{4})(\d{2})(\d{2})", dt)
        ev["start_date"] = ("%s-%s-%s" % (m2.group(1), m2.group(2), m2.group(3))
                            if m2 else "")
        original = _moment(ev.get("recurrence_id", ""), ev.get("recurrence_id_tzid", ""))
        start = _moment(dt, ev.get("dtstart_tzid", ""))
        ev["kept_original_time"] = "" if not original or not start else "yes" if original == start else "no"
        ev.setdefault("recurrence_id", "")
        ev.setdefault("summary", "")
        ev.setdefault("rrule", "")
        ev.setdefault("status", "")
        ev.setdefault("dtend", "")
        ev.setdefault("uid", "")
        ev.setdefault("sequence", "")
        ev.setdefault("last_modified", "")
    return events


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        if parsed.path == "/health":
            self._send(200, {"ok": True})
        elif parsed.path == "/calendars":
            status, raw = _dav("PROPFIND",
                               "/remote.php/dav/calendars/%s/" % urllib.parse.quote(USER))
            if status not in (200, 207):
                self._send(502, {"error": "calendars list failed", "status": status})
                return
            root = ET.fromstring(raw)
            out = []
            for resp in root.findall("D:response", NS):
                href = resp.findtext("D:href", "", NS)
                name = urllib.parse.unquote(href.rstrip("/").rsplit("/", 1)[-1])
                if name and name != USER:
                    out.append({"name": name, "displayname": name})
            self._send(200, out)
        elif parsed.path == "/events":
            names = query.get("calendar", [])
            if not names:
                self._send(400, {"error": "missing ?calendar="})
                return
            status, raw = _dav("PROPFIND", _cal_url(names[0]))
            if status not in (200, 207):
                self._send(502, {"error": "calendar not found", "status": status})
                return
            root = ET.fromstring(raw)
            events = []
            for resp in root.findall("D:response", NS):
                href = resp.findtext("D:href", "", NS)
                if not href.endswith(".ics"):
                    continue
                st, ics = _dav("GET", href)
                if st == 200:
                    events.extend(_parse_ics(ics.decode("utf-8", "replace")))
            events.sort(key=lambda e: (e.get("summary", ""), e.get("recurrence_id", ""),
                                       e.get("uid", "")))
            self._send(200, events)
        else:
            self._send(404, {"error": "unknown path"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/calendars":
            self._send(404, {"error": "unknown path"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            name = json.loads(self.rfile.read(length) or b"{}").get("name", "")
        except ValueError:
            self._send(400, {"error": "bad JSON"})
            return
        if not name or "/" in name:
            self._send(400, {"error": "bad calendar name"})
            return
        body = ('<?xml version="1.0" encoding="UTF-8" ?>'
                '<mkcalendar xmlns="urn:ietf:params:xml:ns:caldav" '
                'xmlns:C="urn:ietf:params:xml:ns:caldav" xmlns:D="DAV:">'
                '<D:set><D:prop><D:displayname>%s</D:displayname>'
                '</D:prop></D:set></mkcalendar>') % name
        status, _ = _dav("MKCALENDAR", _cal_url(name), body)
        if status in (200, 201):
            self._send(200, {"name": name})
        elif status == 405:
            self._send(200, {"name": name, "exists": True})
        else:
            self._send(502, {"error": "MKCALENDAR failed", "status": status})

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        parts = parsed.path.strip("/").split("/")
        if len(parts) != 2 or parts[0] != "calendars":
            self._send(404, {"error": "unknown path"})
            return
        status, _ = _dav("DELETE", _cal_url(parts[1]))
        self._send(200, {"deleted": status in (200, 204, 404)})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
