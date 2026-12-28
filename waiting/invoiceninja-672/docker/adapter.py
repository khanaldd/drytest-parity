"""The probes' view of the invoiceninja-672 server: the quotes and invoices with the kind of each line.

A line has the kind 1 (product) or 2 (task). GET /documents gives them all; GET /turned lists the documents in which a line that is a task line in
an older document (the same text, price and quantity) is a product line. GET /health."""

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


def lines(item):
    return [{"text": (line.get("notes") or line.get("product_key") or "").strip(), "cost": float(line.get("cost") or 0), "quantity": float(line.get("quantity") or 0),
             "kind": "task" if str(line.get("type_id")) == "2" else "product"} for line in item.get("line_items") or []]


def documents():
    found = []
    for kind in ("quotes", "invoices"):
        for item in read(f"/api/v1/{kind}?per_page=100&is_deleted=false")["data"]:
            entries = lines(item)
            found.append({"document": kind[:-1], "number": item.get("number") or "", "made": int(item.get("created_at") or 0), "entries": entries,
                          "lines": [entry["text"] for entry in entries], "kinds": [entry["kind"] for entry in entries]})
    return sorted(found, key=lambda item: item["made"])


def turned():
    found, seen = [], set()
    for item in documents():
        for entry in item["entries"]:
            mark = (entry["text"], entry["cost"], entry["quantity"])
            if entry["kind"] == "product" and mark in seen:
                found.append({"document": item["document"], "number": item["number"], "line": entry["text"]})
        seen |= {(entry["text"], entry["cost"], entry["quantity"]) for entry in item["entries"] if entry["kind"] == "task"}
    return found


VIEWS = {"/health": lambda: {"ok": True}, "/documents": documents, "/turned": turned}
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
