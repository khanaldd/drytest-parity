"""The probes' view of the woocommerce-6530 server: every order with its coupons and what was refunded, and the shop's coupons.
GET /orders, GET /coupons, GET /health."""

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


def orders():
    return [{"number": item.get("number") or "", "status": item.get("status") or "", "total": item.get("total"),
             "products": [line.get("name") or "" for line in item.get("line_items") or []],
             "coupons": [line.get("code") or "" for line in item.get("coupon_lines") or []],
             "number_of_coupons": len(item.get("coupon_lines") or []),
             "refunded": round(-sum(float(part.get("total") or 0) for part in item.get("refunds") or []), 2)}
            for item in read("/wp-json/wc/v3/orders?per_page=50")]


def coupons():
    return [{"code": item.get("code") or "", "amount": item.get("amount"), "kind": item.get("discount_type") or ""}
            for item in read("/wp-json/wc/v3/coupons?per_page=50")]


VIEWS = {"/health": lambda: {"ok": True}, "/orders": orders, "/coupons": coupons}
WATCHED = orders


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
