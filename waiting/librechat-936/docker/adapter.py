"""Makes the start data of the LibreChat server and lists its agents for the probes.

POST /start: the eleven agents of the start data, made by the tester through LibreChat's own API.
GET /teams: every agent that has subagents, with their number and names. GET /agents: the names of all agents.
GET /health: whether the tester can sign in. The adapter signs in itself, because LibreChat's tokens last a quarter of an hour."""

import json
import os
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAMES = ['Booking', 'Budget', 'Catering', 'Contracts', 'Decoration', 'Guests', 'Music', 'Parking', 'Photos', 'Tickets', 'Transport']
# LibreChat answers these calls only to a browser.
BROWSER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
held = {"token": "", "until": 0.0}


def ask(method, path, body=None, token=""):
    headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": BROWSER}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request("http://api:3080" + path, data=None if body is None else json.dumps(body).encode(), method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=20) as answer:
        return json.load(answer)


def token():
    if time.time() > held["until"]:
        held["token"] = ask("POST", "/api/auth/login", {"email": "tester@example.test", "password": os.environ["TESTER_PASSWORD"]})["token"]
        held["until"] = time.time() + 600
    return held["token"]


def listed():
    return ask("GET", "/api/agents?limit=100", token=token())["data"]


def agents():
    return sorted(({"name": item.get("name") or ""} for item in listed()), key=lambda item: item["name"])


def teams():
    known, found = {item["id"]: item.get("name") or "" for item in listed()}, []
    for agent in known:
        whole = ask("GET", f"/api/agents/{agent}/expanded", token=token())
        subs = whole.get("subagents") or {}
        if subs.get("enabled") or subs.get("agent_ids"):
            names = sorted(known.get(one, "?") for one in subs.get("agent_ids") or [])
            found.append({"name": whole.get("name") or "", "subagents": names, "number": len(names)})
    return found


def start():
    for name in NAMES:
        ask("POST", "/api/agents", {"name": name, "description": f"Looks after the {name.lower()} of an event", "instructions": f"Answer questions about the {name.lower()}.",
                                    "provider": "Local", "model": "small-model", "tools": []}, token())
    return {"agents": len(listed())}


def health():
    return {"signed_in": bool(token())}


class Handler(BaseHTTPRequestHandler):
    def answer(self, paths):
        view = paths.get(self.path.split("?")[0])
        try:
            status, found = (200, view()) if view else (404, {"error": "unknown path"})
        except Exception as error:  # noqa: BLE001 - LibreChat is still starting, or refused
            held["until"], status, found = 0.0, 502, {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 - the name http.server calls
        self.answer({"/teams": teams, "/agents": agents, "/health": health})

    def do_POST(self):  # noqa: N802
        self.answer({"/start": start})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
