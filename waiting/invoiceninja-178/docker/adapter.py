"""The probes' view of the invoiceninja-178 server: the invoices with their tax, and the tax the company's settings give a new invoice.

The company is read every two seconds, because an invoice counts as untaxed only when the default tax was stored before the invoice was made.
GET /invoices, GET /untaxed, GET /company, GET /health."""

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


default = {"rate": 0.0, "name": "", "since": 0.0}


def company():
    item = read("/api/v1/companies")["data"][0]
    settings = item.get("settings") or {}
    rate = float(settings.get("tax_rate1") or 0) if int(item.get("enabled_tax_rates") or 0) else 0.0
    with lock:
        if rate != default["rate"]:
            default.update(rate=rate, since=time.time())
        default["name"] = settings.get("tax_name1") or ""
    return [{"default_tax": default["name"], "default_rate": rate, "tax_rates_per_invoice": int(item.get("enabled_tax_rates") or 0)}]


def invoices():
    company()
    found = []
    for item in read("/api/v1/invoices?per_page=100&is_deleted=false&include=client")["data"]:
        lines = item.get("line_items") or []
        rates = [float(item.get(f"tax_rate{n}") or 0) for n in (1, 2, 3)] + [float(line.get(f"tax_rate{n}") or 0) for line in lines for n in (1, 2, 3)]
        with lock:
            late = bool(default["rate"]) and float(item.get("created_at") or 0) > default["since"] + 1
        found.append({"number": item.get("number") or "", "client": (item.get("client") or {}).get("name") or "", "amount": float(item.get("amount") or 0),
                      "highest_tax_rate": max(rates), "made_after_the_default_tax": late})
    return found


def untaxed():
    return [item for item in invoices() if item["made_after_the_default_tax"] and item["amount"] > 0 and not item["highest_tax_rate"]]


VIEWS = {"/health": lambda: {"ok": True}, "/company": company, "/invoices": invoices, "/untaxed": untaxed}
WATCHED = company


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
