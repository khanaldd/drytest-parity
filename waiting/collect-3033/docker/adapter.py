"""Puts the form into ODK Central, and lists for the probes what was sent.

POST /start: the project 'Parity', the form of form.xml and an access for the app; answers the app access's token.
GET /submissions: of each filled form the village, the head and the members in their order.
GET /up: whether Central answers. GET /health: whether the tester can sign in."""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE, FORM = "http://service:8383/v1", "household_visit"
session = {"token": ""}


def ask(method, path, body=None, kind="application/json", token=None):
    data = None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
    headers = {"Content-Type": kind, "X-Forwarded-Proto": "https"}
    if token:
        headers["Authorization"] = "Bearer " + token
    with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, method=method, headers=headers), timeout=30) as answer:
        return answer.read()


def signed_in():
    if not session["token"]:
        body = {"email": "tester@example.test", "password": os.environ["TESTER_PASSWORD"]}
        session["token"] = json.loads(ask("POST", "/sessions", body))["token"]
    return session["token"]


def start():
    token = signed_in()
    project = json.loads(ask("POST", "/projects", {"name": "Parity"}, token=token))["id"]
    if project != 1:
        raise RuntimeError(f"the server is not empty: the new project is number {project}")
    ask("POST", "/projects/1/forms?publish=true", Path("/form.xml").read_bytes(), "application/xml", token)
    access = json.loads(ask("POST", "/projects/1/app-users", {"displayName": "phone"}, token=token))
    ask("POST", f"/projects/1/assignments/app-user/{access['id']}", b"", token=token)
    ask("POST", f"/projects/1/forms/{FORM}/assignments/app-user/{access['id']}", b"", token=token)
    return {"token": access["token"]}


def up():
    try:
        ask("GET", "/projects")
    except urllib.error.HTTPError:  # refused, so it is there
        pass
    return {"up": True}


def plain(tag):
    return tag.rsplit("}", 1)[-1]


def answers(node):
    return {plain(part.tag): (part.text or "").strip() for part in node if not len(part)}


def submissions():
    token, found = signed_in(), []
    for sent in json.loads(ask("GET", f"/projects/1/forms/{FORM}/submissions", token=token)):
        name = urllib.parse.quote(sent["instanceId"], safe="")
        root = ET.fromstring(ask("GET", f"/projects/1/forms/{FORM}/submissions/{name}.xml", token=token))
        members = [answers(part) for part in root if plain(part.tag) == "member"]
        names = [member.get("name", "") for member in members]
        found.append({**answers(root), "members": names, "number_of_members": len(names), "all_names": " | ".join(names), "sent": sent["createdAt"]})
    return sorted(found, key=lambda form: form["sent"])


def health():
    signed_in()
    return {"form": FORM}


GET = {"/submissions": submissions, "/health": health, "/up": up}


class Handler(BaseHTTPRequestHandler):
    def answer(self, paths):
        view = paths.get(self.path.split("?")[0])
        try:
            status, found = (200, view()) if view else (404, {"error": "unknown path"})
        except Exception as error:  # noqa: BLE001 - Central is still starting, or refused
            session["token"] = ""
            status, found = 502, {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 - the name http.server calls
        self.answer(GET)

    def do_POST(self):  # noqa: N802
        self.answer({"/start": start})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
