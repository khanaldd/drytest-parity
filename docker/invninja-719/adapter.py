"""The probes' view of the invninja-719 server: the tasks with their time entries.

Invoice Ninja keeps the time entries of a task as text: [[start, end, description, billable], ...] in seconds, end 0 while the timer runs.
GET /tasks gives them as a list. The tasks are read every two seconds as well, and GET /overwritten lists the tasks to which an entry was
added while one that was stored before is gone: another entry was written over it. A task whose entry was only changed or only removed
does not count. "shortest" is the length of a task's shortest finished entry in seconds: one that was typed in is hours long, the stamp of a
timer that was started and stopped a few seconds. The probes' key comes with each request. GET /health."""

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["NINJA_URL"].rstrip("/")
key = {"value": ""}
last, lost = {}, {}  # by task: the entries of the last reading; what was overwritten
lock = threading.Lock()


def day(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M") if seconds else ""


def tasks():
    request = urllib.request.Request(BASE + "/api/v1/tasks?per_page=100&is_deleted=false",
                                     headers={"X-API-TOKEN": key["value"], "X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        data = json.loads(reply.read())["data"]
    found = []
    for task in data:
        log = [(int(entry[0] or 0), int(entry[1] or 0)) for entry in json.loads(task.get("time_log") or "[]")]
        with lock:
            before = last.get(task["id"], [])
            gone = [entry for entry in before if entry not in log]
            if gone and len(log) > len(before):
                lost.setdefault(task["id"], []).extend(f"{day(start)} to {day(end)}" for start, end in gone)
            last[task["id"]] = log
        found.append({"id": task["id"], "number": task.get("number") or "", "description": task.get("description") or "", "entries": [f"{day(start)} to {day(end)}" for start, end in log],
                      "number_of_entries": len(log), "shortest": min((end - start for start, end in log if end), default=0), "running": any(not end for _start, end in log)})
    return sorted(found, key=lambda task: task["number"])


def overwritten():
    now = tasks()
    with lock:
        return [{**task, "gone": lost[task["id"]]} for task in now if lost.get(task["id"])]


def watch():
    while True:
        try:
            if key["value"]:
                tasks()
        except Exception:  # noqa: BLE001 - the server is still starting
            pass
        time.sleep(2)


VIEWS = {"/health": lambda: {"ok": True}, "/tasks": tasks, "/overwritten": overwritten}
threading.Thread(target=watch, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - the name http.server calls
        views = VIEWS
        key["value"] = self.headers.get("X-API-TOKEN") or key["value"]
        view = views.get(urllib.parse.urlparse(self.path).path)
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
