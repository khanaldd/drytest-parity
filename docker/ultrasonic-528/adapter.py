"""The probes' view of the Navidrome account's playlists, as plain JSON (GET /playlists, GET /health).

The Subsonic API takes the account as query parameters (u, t = md5(password + salt), s) on every request, and a
playlist's songs come from a second request per playlist. The tool's probes send the account as a header and read one
GET answer, so this service makes both Subsonic requests and answers one list: each playlist's name, its number of
songs and the song titles in order."""

import hashlib
import json
import os
import secrets
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = os.environ["SUBSONIC_HOST"]
USER = os.environ["SUBSONIC_USER"]
PASSWORD = os.environ["SUBSONIC_PASSWORD"]


def subsonic(method, **params):
    salt = secrets.token_hex(6)
    query = {"u": USER, "t": hashlib.md5((PASSWORD + salt).encode()).hexdigest(), "s": salt, "v": "1.16.1",
             "c": "parity", "f": "json", **params}
    with urllib.request.urlopen(f"{HOST}/rest/{method}?{urllib.parse.urlencode(query, doseq=True)}", timeout=10) as reply:
        answer = json.loads(reply.read())["subsonic-response"]
    if answer.get("status") != "ok":
        raise RuntimeError(f"{method}: {answer.get('error')}")
    return answer


def playlists():
    found = []
    for entry in subsonic("getPlaylists").get("playlists", {}).get("playlist", []):
        songs = subsonic("getPlaylist", id=entry["id"]).get("playlist", {}).get("entry", [])
        found.append({"name": entry.get("name"), "count": len(songs), "songs": [song.get("title") for song in songs]})
    return found


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        try:
            if self.path.startswith("/health"):
                status, body = 200, {"ok": True}
            elif self.path.startswith("/playlists"):
                status, body = 200, playlists()
            else:
                status, body = 404, {"error": "unknown path"}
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


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
