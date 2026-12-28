"""The probes' view of the untare-56 server: the recipes and the entries of the meal plan. GET /recipes, GET /meal_plan, GET /health."""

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


def results(path):
    answer = read(path)
    return answer["results"] if isinstance(answer, dict) else answer


def recipes():
    return [{"name": item.get("name") or "", "servings": item.get("servings")} for item in results("/api/recipe/?page_size=100")]


def meal_plan():
    return [{"recipe": (item.get("recipe") or {}).get("name") or "", "title": item.get("title") or "", "meal_type": (item.get("meal_type") or {}).get("name") or "",
             "from_date": str(item.get("from_date") or "")[:10], "servings": item.get("servings")} for item in results("/api/meal-plan/")]


VIEWS = {"/health": lambda: {"ok": True}, "/recipes": recipes, "/meal_plan": meal_plan}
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
