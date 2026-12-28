"""The probes' view of the invoiceninja-265 server: the tasks with the hours they logged, and the hours that invoices bill for them.

Invoice Ninja keeps the time entries of a task as text: [[start, end, description, billable], ...] in seconds, end 0 while the timer runs.
An invoice line names its task. GET /tasks, GET /billed (every invoice line made from a task), GET /health."""

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["SERVER_URL"].rstrip("/")
HEADER = "X-API-TOKEN"
key = {"value": ""}  # the probes' key comes with each request
lock = threading.Lock()


def read(path):
    request = urllib.request.Request(BASE + path, headers={HEADER: key["value"], "X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.loads(reply.read())


def tasks():
    found = []
    for item in read("/api/v1/tasks?per_page=100&is_deleted=false")["data"]:
        log = [entry for entry in json.loads(item.get("time_log") or "[]") if entry and entry[0]]
        stopped = [max(0, int(entry[1] or 0) - int(entry[0])) for entry in log if entry[1]]
        found.append({"id": item["id"], "description": item.get("description") or "", "entries": len(log), "running": len(stopped) < len(log),
                      "hours": round(sum(stopped) / 3600, 2)})
    return found


def billed():
    known = {task["id"]: task for task in tasks()}
    found = []
    for item in read("/api/v1/invoices?per_page=100&is_deleted=false")["data"]:
        for line in item.get("line_items") or []:
            task = known.get(line.get("task_id") or "")
            if task:
                found.append({"invoice": item.get("number") or "", "task": task["description"], "entries": task["entries"], "running": task["running"],
                              "logged_hours": task["hours"], "billed_hours": float(line.get("quantity") or 0)})
    return found


VIEWS = {"/health": lambda: {"ok": True}, "/tasks": tasks, "/billed": billed}
WATCHED = tasks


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
