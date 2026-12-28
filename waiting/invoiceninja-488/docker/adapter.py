"""The probes' view of the invoiceninja-488 server: the expenses with their currency and the currency of the company's settings.

The company is read every two seconds, because an expense counts only when the company's currency was stored before the expense was made.
GET /expenses, GET /other_currency (expenses in another currency than the company's), GET /health."""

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


company = {"currency": "", "since": 0.0}


def settings():
    currency = str((read("/api/v1/companies")["data"][0].get("settings") or {}).get("currency_id") or "1")
    with lock:
        if currency != company["currency"]:
            company.update(currency=currency, since=time.time())
    return currency


def expenses():
    currency = settings()
    vendors = {vendor["id"]: vendor.get("name") or "" for vendor in read("/api/v1/vendors?per_page=100")["data"]}
    return [{"number": item.get("number") or "", "amount": float(item.get("amount") or 0), "vendor": vendors.get(item.get("vendor_id"), ""),
             "currency_id": str(item.get("currency_id") or currency), "company_currency_id": currency,
             "made_after_the_currency": float(item.get("created_at") or 0) > company["since"] + 1}
            for item in read("/api/v1/expenses?per_page=100&is_deleted=false")["data"]]


def other_currency():
    return [item for item in expenses() if item["made_after_the_currency"] and item["vendor"] and item["currency_id"] != item["company_currency_id"]]


VIEWS = {"/health": lambda: {"ok": True}, "/expenses": expenses, "/other_currency": other_currency}
WATCHED = settings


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
