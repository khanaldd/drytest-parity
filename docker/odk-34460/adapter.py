"""Puts the form into ODK Central, and lists for the probes what was sent.

POST /start: the project 'Parity', the form of form.xml and an access for the app; answers the app access's token.
GET /submissions: of each filled form the answers of its first page, and the eight ratings as one list ("" for one without an answer).
GET /up: whether Central and its web forms (Enketo) answer: a form published before Enketo is there cannot be opened on the website.
GET /web-form: whether the form can be opened on the website. GET /health: whether the tester can sign in."""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE, WEB_FORMS, FORM = "http://service:8383/v1", "http://proxy:8005/-/", "odk34460"
RATINGS = ("distribution", "entitlements", "quality", "quantity", "timeliness", "staff_conduct", "safety", "overall")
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
    urllib.request.urlopen(WEB_FORMS, timeout=30).close()
    return {"up": True}


def plain(tag):
    return tag.rsplit("}", 1)[-1]


def answers(root, group):
    return {plain(part.tag): (part.text or "").strip() for found in root if plain(found.tag) == group for part in found}


def submissions():
    token, found = signed_in(), []
    for sent in json.loads(ask("GET", f"/projects/1/forms/{FORM}/submissions", token=token)):
        name = urllib.parse.quote(sent["instanceId"], safe="")
        root = ET.fromstring(ask("GET", f"/projects/1/forms/{FORM}/submissions/{name}.xml", token=token))
        given = answers(root, "group2")
        ratings = [given.get(rating, "") for rating in RATINGS]
        found.append({**answers(root, "group1"), "ratings": ratings, "ratings_given": sum(map(bool, ratings)), "sent": sent["createdAt"]})
    return sorted(found, key=lambda form: form["sent"])


def health():
    signed_in()
    return {"form": FORM}


def web_form():
    """Central asks Enketo for the web form's address at once, or some seconds later in the background."""
    if not json.loads(ask("GET", f"/projects/1/forms/{FORM}", token=signed_in())).get("enketoId"):
        raise RuntimeError("Enketo has given the form no address yet")
    return {"ready": True}


GET = {"/web-form": web_form, "/submissions": submissions, "/health": health, "/up": up}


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
