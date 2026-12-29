"""Lists the account's photos for the tool's probes: GET /photos (the caller's x-api-key is passed on to Immich), GET /health.

Immich lists photos with their stored place only in answer to a POST (search/metadata); the probes read with GET. Read only."""
import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.environ["IMMICH_URL"].rstrip("/")


def place(exif):
    """The stored coordinates as one text, "45.4642,9.1900", or "none"."""
    latitude, longitude = exif.get("latitude"), exif.get("longitude")
    return "none" if latitude is None or longitude is None else f"{latitude:.4f},{longitude:.4f}"


def photos(key):
    request = urllib.request.Request(BASE + "/api/search/metadata", json.dumps({"withExif": True, "size": 200}).encode(),
                                     {"x-api-key": key, "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        items = json.load(reply)["assets"]["items"]
    return [{"name": item["originalFileName"], "place": place(item.get("exifInfo") or {})} for item in items]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            return self.answer(200, {"ok": True})
        if self.path.split("?")[0] != "/photos":
            return self.answer(404, {"error": "unknown path"})
        try:
            self.answer(200, photos(self.headers.get("x-api-key") or ""))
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
