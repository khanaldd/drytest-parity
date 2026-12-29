"""The probes' view of the etar-1904 server: the events of the account's calendars, as plain JSON.

Nextcloud answers CalDAV in XML and keeps an event as an .ics file (VEVENT). GET /events lists every event of every calendar;
?calendar=NAME keeps those of one calendar. Start and end are the wall time in LOCAL_ZONE (America/New_York), whatever zone the
file writes them in; "zone" is the zone's name in the file. ?asked=YYYY-MM-DD adds
"days_from_asked": how many days the event starts after that day (-1: the day before). GET /calendars lists the calendars with the number of their events.
GET /health."""

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

BASE = os.environ["NEXTCLOUD_URL"].rstrip("/")
USER = os.environ["NEXTCLOUD_USER"]
BASIC = "Basic " + base64.b64encode(f"{USER}:{os.environ['NEXTCLOUD_PASSWORD']}".encode()).decode()
LOCAL = ZoneInfo(os.environ.get("LOCAL_ZONE", "UTC"))
D, C = "{DAV:}", "{urn:ietf:params:xml:ns:caldav}"


def ask(method, path, body):
    request = urllib.request.Request(BASE + path, body.encode(), {"Authorization": BASIC, "Depth": "1", "Content-Type": "application/xml"}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, reply.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def calendars():
    """(address, name) of every calendar that can hold events, without the one Nextcloud makes of the contacts' birthdays."""
    status, answer = ask("PROPFIND", f"/remote.php/dav/calendars/{urllib.parse.quote(USER)}/",
                         '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:displayname/><d:resourcetype/>'
                         "<c:supported-calendar-component-set/></d:prop></d:propfind>")
    if status != 207:
        raise RuntimeError(f"the list of calendars: HTTP {status}")
    found = []
    for response in ET.fromstring(answer).iter(D + "response"):
        place = response.findtext(D + "href", "")
        kinds = [comp.get("name") for comp in response.iter(C + "comp")]
        if response.find(f".//{D}resourcetype/{C}calendar") is None or (kinds and "VEVENT" not in kinds) or "contact_birthdays" in place:
            continue
        found.append((place, next((name.text for name in response.iter(D + "displayname") if name.text), "")
                      or urllib.parse.unquote(place.rstrip("/").rsplit("/", 1)[-1])))
    return found


def parts(ics):
    """The fields of every VEVENT in the file, each as (parameters, value); those of an alarm inside it do not count."""
    lines, events, inside = [], [], []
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
            if inside == ["VCALENDAR", "VEVENT"]:
                events.append({})
        elif name.upper() == "END" and inside:
            inside.pop()
        elif inside == ["VCALENDAR", "VEVENT"]:
            events[-1].setdefault(name.upper(), (dict(p.split("=", 1) for p in parameters if "=" in p), value.strip()))
    return events


def moment(field):
    """(date, time, zone) of a DTSTART or DTEND; the time is "" for a whole day."""
    parameters, value = field
    zone = parameters.get("TZID", "").strip('"')
    if re.fullmatch(r"\d{8}", value):
        return f"{value[:4]}-{value[4:6]}-{value[6:]}", "", ""
    if not re.fullmatch(r"\d{8}T\d{6}Z?", value):
        return value, "", zone
    when = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        when, zone = when.replace(tzinfo=timezone.utc).astimezone(LOCAL), "UTC"
    elif zone:
        try:
            when = when.replace(tzinfo=ZoneInfo(zone)).astimezone(LOCAL)
        except Exception:  # noqa: BLE001 - a zone name of the app's own: the time as it is written
            pass
    return when.strftime("%Y-%m-%d"), when.strftime("%H:%M"), zone


def events(wanted="", asked=""):
    query = ('<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-data/></d:prop><c:filter>'
             '<c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT"/></c:comp-filter></c:filter></c:calendar-query>')
    found = []
    for place, name in calendars():
        if wanted and name != wanted:
            continue
        status, answer = ask("REPORT", place, query)
        if status != 207:
            raise RuntimeError(f"the calendar {name}: HTTP {status}")
        for data in ET.fromstring(answer).iter(C + "calendar-data"):
            for event in parts(data.text or ""):
                nothing = ({}, "")
                start_date, start_time, zone = moment(event.get("DTSTART", nothing))
                end_date, end_time, _ = moment(event.get("DTEND", nothing))
                entry = {"calendar": name, "title": re.sub(r"\\(.)", r"\1", event.get("SUMMARY", nothing)[1]), "start_date": start_date, "start_time": start_time,
                         "end_date": end_date, "end_time": end_time, "zone": zone, "all_day": bool(start_date) and not start_time,
                         "repeats": event.get("RRULE", nothing)[1], "uid": event.get("UID", nothing)[1]}
                if asked:
                    try:
                        entry["days_from_asked"] = (date.fromisoformat(start_date) - date.fromisoformat(asked)).days
                    except ValueError:
                        entry["days_from_asked"] = None
                found.append(entry)
    return sorted(found, key=lambda event: (event["title"], event["calendar"], event["start_date"], event["uid"]))


def counts():
    every = events()
    return [{"calendar": name, "events": sum(event["calendar"] == name for event in every)} for name in sorted(name for _, name in calendars())]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - the name http.server calls
        url = urllib.parse.urlparse(self.path)
        given = {key: values[0] for key, values in urllib.parse.parse_qs(url.query).items()}
        views = {"/health": lambda: {"ok": True}, "/calendars": counts, "/events": lambda: events(given.get("calendar", ""), given.get("asked", ""))}
        view = views.get(url.path)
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
