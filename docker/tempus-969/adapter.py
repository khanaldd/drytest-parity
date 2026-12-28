"""The probes' view of the Navidrome account's playlists, as plain JSON, with what happened to each since the last look.

The Subsonic API takes the account in every request's query and gives a playlist's songs in a second request, which a probe (one
GET) cannot do. GET /playlists: name, public or not, the songs, and "private_since_songs_were_added": the playlist was public at
an earlier look, has more songs now and is private. A playlist made private by hand has no more songs and does not count."""

import hashlib
import json
import os
import secrets
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PUBLIC = {}  # a playlist's id: how many songs it had when it was last seen as public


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
        public = bool(entry.get("public"))
        if public:
            PUBLIC[entry["id"]] = len(songs)
        turned = not public and len(songs) > PUBLIC.get(entry["id"], len(songs))
        found.append({"name": entry.get("name"), "public": public, "count": len(songs), "songs": songs,
                      "private_since_songs_were_added": turned})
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
