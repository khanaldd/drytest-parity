"""The probes' view of the etar-2273 server as plain JSON, and the starting data of each run.

GET /events?calendar=NAME: the events with their reminders (the TRIGGER of each alarm). POST /calendars {"name"}: a calendar;
POST /events {"calendar", "summary"}: an event in it for tomorrow from 15:00 to 16:00 UTC, without a reminder. DELETE /calendars/NAME."""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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


def _parse_ics(text):
    """One .ics file -> a list of VEVENT dicts (raw values, no guessing)."""
    events, cur = [], None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {"attendees": [], "reminders": []}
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
            elif name == "TRIGGER":
                cur["reminders"].append(value)
            elif name in ("UID", "SUMMARY", "DTSTART", "DTEND", "RRULE",
                          "STATUS", "RECURRENCE-ID", "SEQUENCE",
                          "LAST-MODIFIED", "CREATED"):
                key = name.lower().replace("-", "_")
                cur[key] = value
                if name == "DTSTART":
                    cur["dtstart_tzid"] = params.get("TZID", "")
    for ev in events:
        ev["attendees"] = ", ".join(ev.get("attendees", []))
        ev["reminders"] = ", ".join(ev["reminders"])
        dt = ev.get("dtstart", "")
        m = re.search(r"T(\d{2})(\d{2})", dt)
        ev["start_time"] = "%s:%s" % (m.group(1), m.group(2)) if m else ""
        m2 = re.match(r"(\d{4})(\d{2})(\d{2})", dt)
        ev["start_date"] = ("%s-%s-%s" % (m2.group(1), m2.group(2), m2.group(3))
                            if m2 else "")
        ev.setdefault("recurrence_id", "")
        ev.setdefault("summary", "")
        ev.setdefault("rrule", "")
        ev.setdefault("status", "")
        ev.setdefault("dtend", "")
        ev.setdefault("uid", "")
        ev.setdefault("sequence", "")
        ev.setdefault("last_modified", "")
    return events


def _new_event(calendar, summary):
    day, uid = time.strftime("%Y%m%d", time.localtime(time.time() + 86400)), re.sub(r"\W+", "-", summary).lower()
    ics = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//parity//etar-2273//EN", "BEGIN:VEVENT", "UID:" + uid,
                       "DTSTAMP:%sT000000Z" % time.strftime("%Y%m%d", time.gmtime()), "DTSTART:%sT150000Z" % day, "DTEND:%sT160000Z" % day,
                       "SUMMARY:" + summary, "END:VEVENT", "END:VCALENDAR", ""])
    status, _ = _dav("PUT", _cal_url(calendar) + uid + ".ics", ics, "text/calendar; charset=utf-8")
    return (200, {"uid": uid}) if status in (201, 204) else (502, {"error": "the event was not stored", "status": status})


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
        if parsed.path not in ("/calendars", "/events"):
            self._send(404, {"error": "unknown path"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            asked = json.loads(self.rfile.read(length) or b"{}")
            name = asked.get("name" if parsed.path == "/calendars" else "calendar", "")
        except ValueError:
            self._send(400, {"error": "bad JSON"})
            return
        if not name or "/" in name:
            self._send(400, {"error": "bad calendar name"})
            return
        if parsed.path == "/events":
            self._send(*_new_event(name, str(asked.get("summary", ""))))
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
