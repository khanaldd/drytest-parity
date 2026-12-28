"""Lists the purchases of the shop for the probes: how often each product was booked.

GET /bought: name, amount in stock and number of purchases of every product that was bought. GET /list: the products on the shopping list.
Both pass the caller's own GROCY-API-KEY header on. GET /health: grocy's own answer about its version."""

import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def ask(path, key):
    request = urllib.request.Request("http://grocy/api" + path, headers={"GROCY-API-KEY": key, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        return json.load(answer)


def names(key):
    return {str(item["id"]): item["name"] for item in ask("/objects/products", key)}


def bought(key):
    known, found = names(key), {}
    for row in ask("/objects/stock_log", key):
        if row["transaction_type"] == "purchase" and not int(row.get("undone") or 0):
            item = found.setdefault(str(row["product_id"]), {"product": known.get(str(row["product_id"]), "?"), "amount": 0.0, "purchases": 0})
            item["amount"], item["purchases"] = item["amount"] + float(row["amount"]), item["purchases"] + 1
    return list(found.values())


def wanted(key):
    known = names(key)
    return [{"product": known.get(str(item["product_id"]), ""), "note": item.get("note") or "", "amount": float(item["amount"])} for item in ask("/objects/shopping_list", key)]


def health(key):
    return ask("/system/info", key)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        view = {"/bought": bought, "/list": wanted, "/health": health}.get(self.path.split("?")[0])
        try:
            status, found = (200, view(self.headers.get("GROCY-API-KEY") or "")) if view else (404, {"error": "unknown path"})
        except Exception as error:  # noqa: BLE001 - grocy is still starting, or refused
            status, found = getattr(error, "code", 502), {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
