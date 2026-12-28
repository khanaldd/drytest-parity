"""Seed and verify the isolated Navidrome playlist used by Trackhop issue 96."""
import base64
import hmac
import json
import plistlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from subsonic_adapter import PASSWORD, USER, playlists, subsonic

with Path("/fixtures/Library.xml").open("rb") as source:
    library = plistlib.load(source)
playlist = library["Playlists"][0]
titles = [library["Tracks"][str(item["Track ID"])]["Name"] for item in playlist["Playlist Items"]]
shuffled = [titles[index] for index in (2, 0, 5, 1, 4, 3)]
auth = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()


def seed_playlist():
    albums = subsonic("getAlbumList2", type="alphabeticalByName").get("albumList2", {}).get("album", [])
    album = next((item for item in albums if item.get("name") == "Road Songs"), None)
    songs = subsonic("getAlbum", id=album["id"])["album"].get("song", []) if album else []
    ids = {song["title"]: song["id"] for song in songs if song.get("album") == "Road Songs"}
    if set(ids) != set(titles):
        raise RuntimeError("Navidrome has not indexed all six fixture tracks")
    entries = subsonic("getPlaylists").get("playlists", {}).get("playlist", [])
    existing = next((entry for entry in entries if entry["name"] == playlist["Name"]), None)
    target = {"playlistId": existing["id"]} if existing else {"name": playlist["Name"]}
    subsonic("createPlaylist", **target, songId=[ids[title] for title in shuffled])
    saved = next((entry for entry in playlists() if entry["name"] == playlist["Name"]), None)
    if saved is None or saved["songs"] != shuffled:
        raise RuntimeError("Navidrome returned a different track order after seeding")
    return saved


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def dispatch(self, method):
        if not hmac.compare_digest(self.headers.get("Authorization", ""), auth):
            self.reply(401, {"error": "sign in"})
            return
        try:
            if method == "POST" and self.path == "/fixtures/playlist":
                self.reply(200, seed_playlist())
            elif method == "GET" and self.path == "/health":
                subsonic("ping")
                self.reply(200, {"user": USER})
            elif method == "GET" and self.path == "/playlists":
                self.reply(200, [entry for entry in playlists() if entry["name"] == playlist["Name"]])
            else:
                self.reply(404, {})
        except (OSError, RuntimeError, ValueError) as exc:
            self.reply(503, {"error": type(exc).__name__})

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
