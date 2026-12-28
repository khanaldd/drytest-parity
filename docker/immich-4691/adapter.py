"""Lists the account's photos for the tool's probes: GET /photos, GET /described (only those that have a description;
the caller's x-api-key is passed on to Immich), GET /health.

One entry per photo: its name and its description. Immich gives the description with one photo at a time. Read only."""
import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["IMMICH_URL"].rstrip("/")


def ask(path, key):
    request = urllib.request.Request(BASE + path, headers={"x-api-key": key, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.load(reply)


def photos(key):
    found = [ask(f"/api/asset/assetById/{item['id']}", key) for item in ask("/api/asset", key)]
    return [{"name": item["originalFileName"], "description": (item.get("exifInfo") or {}).get("description") or ""} for item in found]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            return self.answer(200, {"ok": True})
        path = self.path.split("?")[0]
        if path not in ("/photos", "/described"):
            return self.answer(404, {"error": "unknown path"})
        try:
            found = photos(self.headers.get("x-api-key") or "")
            self.answer(200, [photo for photo in found if photo["description"] or path == "/photos"])
        except urllib.error.HTTPError as exc:
            self.answer(exc.code, {"error": f"Immich answered HTTP {exc.code}"})
        except (OSError, KeyError, ValueError) as exc:
            self.answer(502, {"error": f"{type(exc).__name__}: {exc}"})

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
