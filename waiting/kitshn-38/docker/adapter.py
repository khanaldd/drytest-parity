"""The probes' view of the kitshn-38 server: the recipes with their steps.

GET /recipes gives them. They are read every two seconds as well, and GET /shrunk lists the recipes that had more steps before, with what is
missing now. Tandoor keeps no earlier state of a recipe. GET /health."""

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["SERVER_URL"].rstrip("/")
HEADER = "Authorization"
key = {"value": ""}  # the probes' key comes with each request
lock = threading.Lock()


def read(path):
    request = urllib.request.Request(BASE + path, headers={HEADER: key["value"], "X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.loads(reply.read())


most = {}  # by recipe: the steps (id and text) of the reading with the most steps


def recipes():
    found = []
    for entry in read("/api/recipe/?page_size=100")["results"]:
        item = read(f"/api/recipe/{entry['id']}/")
        steps = {step["id"]: (step.get("instruction") or step.get("name") or "").strip() for step in item.get("steps") or []}
        with lock:
            if len(steps) >= len(most.get(entry["id"], {})):
                most[entry["id"]] = steps
        found.append({"id": entry["id"], "name": item.get("name") or "", "number_of_steps": len(steps), "steps": list(steps.values())})
    return found


def shrunk():
    now = recipes()
    with lock:
        return [{**item, "had_steps": len(most[item["id"]]), "gone": [text for text in most[item["id"]].values() if text not in item["steps"]]}
                for item in now if len(most[item["id"]]) > item["number_of_steps"]]


VIEWS = {"/health": lambda: {"ok": True}, "/recipes": recipes, "/shrunk": shrunk}
WATCHED = recipes


def watch():
    while True:
        try:
            if key["value"]:
                WATCHED()
        except Exception:  # noqa: BLE001 - the server is still starting
            pass
        time.sleep(2)


threading.Thread(target=watch, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - the name http.server calls
        key["value"] = self.headers.get(HEADER) or key["value"]
        view = VIEWS.get(urllib.parse.urlparse(self.path).path)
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
