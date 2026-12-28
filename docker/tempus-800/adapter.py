"""The probes' view of the Navidrome account's playlists, as plain JSON.

The Subsonic API takes the account in every request's query and gives a playlist's songs in a second request, which a probe (one
GET) cannot do. GET /playlists: name, the songs in their order, and "repeated": how many entries are songs that the playlist
already has further up (the report: the edited list is added to the end instead of taking the old one's place)."""

import hashlib
import json
import os
import secrets
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def subsonic(method, **params):
    salt = secrets.token_hex(6)
    query = {"u": os.environ["SUBSONIC_USER"], "t": hashlib.md5((os.environ["SUBSONIC_PASSWORD"] + salt).encode()).hexdigest(),
             "s": salt, "v": "1.16.1", "c": "parity", "f": "json", **params}
    with urllib.request.urlopen(f"http://navidrome:4533/rest/{method}?{urllib.parse.urlencode(query)}", timeout=10) as reply:
        answer = json.loads(reply.read())["subsonic-response"]
    if answer.get("status") != "ok":
        raise RuntimeError(f"{method}: {answer.get('error')}")
    return answer


def playlists(_headers):
    found = []
    for entry in subsonic("getPlaylists").get("playlists", {}).get("playlist", []):
        songs = [song.get("title") for song in subsonic("getPlaylist", id=entry["id"]).get("playlist", {}).get("entry", [])]
        found.append({"name": entry.get("name"), "count": len(songs), "songs": songs, "repeated": len(songs) - len(set(songs))})
    return found


PATHS = {"/health": lambda _headers: {"ok": bool(subsonic("ping"))}, "/playlists": playlists}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        try:
            read = PATHS.get(self.path.split("?")[0])
            status, body = (200, read(self.headers)) if read else (404, {"error": "unknown path"})
        except Exception as exc:  # noqa: BLE001 - the server is not ready or answered an error
            status, body = 502, {"error": str(exc)}
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
