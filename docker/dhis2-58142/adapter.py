"""The probes' view of the program 'Parity Tracker 58142': each registered person with the visits.

GET /cases: of each person on the server the names, how many visits are stored and with which implementing partner, and how many visits
were sent without a partner of the program. The last comes from what the proxy wrote down (compose.yml): DHIS2 refuses such a visit and
keeps nothing of it, so the stored data alone would look like a case whose visit was not yet sent. GET /health."""

import base64
import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROGRAM, UNIT, COMBO = "ParityPrg58", "ParityOU581", "ParityCC581"
FIRST, LAST = "ParityFN581", "ParityLN581"


def ask(path):
    login = base64.b64encode(f"{os.environ['DHIS2_USER']}:{os.environ['DHIS2_PASSWORD']}".encode()).decode()
    request = urllib.request.Request("http://dhis2:8080/api/" + path, headers={"Authorization": "Basic " + login})
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.loads(reply.read())


def partners():
    """The partner's name by its attribute option combination, and by its category option."""
    found = ask(f"categoryOptionCombos?filter=categoryCombo.id:eq:{COMBO}&fields=id,name,categoryOptions[id,name]&paging=false")
    names = {}
    for combo in found["categoryOptionCombos"]:
        names[combo["id"]] = combo["name"]
        names.update({option["id"]: option["name"] for option in combo["categoryOptions"]})
    return names


def visits_in(value):
    """Every visit in something that was sent, wherever it stands in it (both of DHIS2's tracker formats)."""
    if isinstance(value, dict):
        if value.get("programStage") and value.get("event") and "dataValues" in value:
            yield value
        for part in value.values():
            yield from visits_in(part)
    elif isinstance(value, list):
        for part in value:
            yield from visits_in(part)


def owner(visit):
    return visit.get("trackedEntity") or visit.get("trackedEntityInstance")


def sent():
    """The last form in which each visit was sent, by its number."""
    found = {}
    try:
        lines = open("/sent/tracker.log", encoding="utf-8").read().splitlines()
    except FileNotFoundError:
        return found
    for line in lines:
        try:
            entry = json.loads(line)
            body = json.loads(entry["body"]) if entry["method"] in ("POST", "PUT") and entry["body"] else None
        except ValueError:
            continue
        found.update({visit["event"]: visit for visit in visits_in(body)})
    return found


def cases():
    names = partners()
    people = ask(f"tracker/trackedEntities?program={PROGRAM}&orgUnit={UNIT}&fields=trackedEntity,attributes[attribute,value],enrollments[enrollment]&paging=false")
    stored = ask(f"tracker/events?program={PROGRAM}&fields=event,attributeOptionCombo,status,enrollment,trackedEntity&paging=false")
    stored = stored.get("instances") or stored.get("events") or []
    unknown = [visit for visit in sent().values() if not names.get(visit.get("attributeOptionCombo"))
               and not names.get(visit.get("attributeCategoryOptions"))]
    found = []
    for person in people.get("instances") or people.get("trackedEntities") or []:
        number, enrolled = person["trackedEntity"], {part["enrollment"] for part in person.get("enrollments") or []}
        given = {part["attribute"]: part["value"] for part in person.get("attributes") or []}
        mine = [visit for visit in stored if visit.get("enrollment") in enrolled or owner(visit) == number]
        kept = {visit["event"] for visit in mine if names.get(visit.get("attributeOptionCombo"))}
        lost = [visit for visit in unknown if visit["event"] not in kept and (visit.get("enrollment") in enrolled or owner(visit) == number)]
        found.append({"first_name": given.get(FIRST, ""), "last_name": given.get(LAST, ""), "visits": len(mine),
                      "partners": sorted(names.get(visit.get("attributeOptionCombo"), "") for visit in mine),
                      "status": sorted(visit.get("status", "") for visit in mine), "sent_without_partner": len(lost)})
    return sorted(found, key=lambda case: (case["first_name"], case["last_name"]))


VIEWS = {"/cases": cases, "/health": lambda: {"user": ask("me?fields=username")["username"], "partners": len(partners())}}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        view = VIEWS.get(self.path.split("?")[0])
        try:
            status, found = (200, view()) if view else (404, {"error": "unknown path"})
        except Exception as error:  # noqa: BLE001 - DHIS2 is still starting, or refused
            status, found = 502, {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
