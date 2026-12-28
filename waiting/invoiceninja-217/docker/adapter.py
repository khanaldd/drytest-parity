"""The probes' view of the invoiceninja-217 server: the quotes and invoices with the order of their lines.

GET /documents gives them. They are read every two seconds as well, and GET /moved lists the documents from which a line was removed while the
lines that stayed changed their order among themselves. A document whose lines were only added to, only removed or only sorted does not
count. GET /health."""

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


order, moved = {}, {}  # by document: the names of its lines at the last reading; what moved


def documents():
    found = []
    for kind in ("quotes", "invoices"):
        for item in read(f"/api/v1/{kind}?per_page=100&is_deleted=false")["data"]:
            lines = item.get("line_items") or []
            names = [(line.get("product_key") or line.get("notes") or "").strip() for line in lines]
            with lock:
                before = order.get(item["id"], names)
                stayed = [name for name in before if name in names]
                if len(names) < len(before) and len(set(before)) == len(before) and stayed != [name for name in names if name in before]:
                    moved[item["id"]] = {"was": before, "is": names}
                order[item["id"]] = names
            found.append({"id": item["id"], "kind": kind[:-1], "number": item.get("number") or "", "lines": names,
                          "types": ["task" if str(line.get("type_id")) == "2" else "product" for line in lines]})
    return found


def jumped():
    now = documents()
    with lock:
        return [{**item, **moved[item["id"]]} for item in now if item["id"] in moved]


VIEWS = {"/health": lambda: {"ok": True}, "/documents": documents, "/moved": jumped}
WATCHED = documents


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
