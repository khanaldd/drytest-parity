"""The probes' view of the piwigo-166 server: the photos of all albums, as plain JSON.

Piwigo 13.3.0 has no API keys: its API wants a session cookie, which a probe (one GET) cannot get, so the adapter signs in with the
test's account. An uploaded photo waits up to five minutes in Piwigo's "lounge" before the albums show it; as the crawl repository's
proof does, the lounge is emptied (pwg.images.emptyLounge) before the photos are read. GET /photos: one entry for each photo, with its
file name, title, albums, tags, privacy level (0: everybody), creation date and place. GET /health."""

import http.cookiejar
import json
import os
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE, USER = os.environ["PIWIGO_URL"].rstrip("/"), os.environ["PIWIGO_USER"]
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
lock = threading.Lock()


def ask(method, **fields):
    data = urllib.parse.urlencode({"method": method, **fields}).encode()
    with OPENER.open(urllib.request.Request(BASE + "/ws.php?format=json", data), timeout=30) as reply:
        answer = json.loads(reply.read())
    if answer.get("stat") != "ok":
        raise ValueError(f"{method}: {answer.get('message')}")
    return answer["result"]


def sign_in():
    if ask("pwg.session.getStatus")["username"] != USER:
        ask("pwg.session.login", username=USER, password=os.environ["PIWIGO_PASSWORD"])
        if ask("pwg.session.getStatus")["username"] != USER:
            raise ValueError("Piwigo did not keep the sign-in")


def photos():
    with lock:
        sign_in()
        ask("pwg.images.emptyLounge")
        albums = {}  # by photo: the names of its albums
        for album in ask("pwg.categories.getList", recursive="true")["categories"]:
            page = 0
            while True:
                images = ask("pwg.categories.getImages", cat_id=album["id"], per_page=100, page=page)["images"]
                for image in images:
                    albums.setdefault(int(image["id"]), []).append(album["name"])
                page += 1
                if len(images) < 100:
                    break
        found = []
        for number, names in albums.items():
            info = ask("pwg.images.getInfo", image_id=number)
            tags = sorted(tag["name"] for tag in info.get("tags") or [])
            found.append({
                "id": number, "file": info.get("file") or "", "name": info.get("name") or "", "albums": sorted(names), "tags": tags,
                "number_of_tags": len(tags), "level": int(info.get("level") or 0), "date_creation": info.get("date_creation") or "",
                "latitude": str(info.get("latitude") or ""), "longitude": str(info.get("longitude") or "")})
        return sorted(found, key=lambda photo: photo["id"])


VIEWS = {"/health": lambda: {"ok": True}, "/photos": photos}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 - the name http.server calls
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
