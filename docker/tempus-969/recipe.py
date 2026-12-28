"""Account recipe for the tempus-969 server (Navidrome 0.63.2): the first user, the music and one public playlist.

As in the crawl repository's proof (harness/prove_tempus969.py): the playlist 'Parity Public 969' is public and holds Parity
Track 1. The Subsonic API cannot make a playlist public, so the recipe does it over Navidrome's own API. The 'token' is the HTTP
Basic value of the account; the probes go to adapter.py, which holds the account itself."""

import base64
import hashlib
import secrets
import time
import urllib.parse

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

PLAYLIST = "Parity Public 969"


def _subsonic(ctx: SiteContext, method: str, **params: str) -> dict:
    salt = secrets.token_hex(6)
    query = {"u": ctx.username, "t": hashlib.md5((ctx.password + salt).encode()).hexdigest(), "s": salt,
             "v": "1.16.1", "c": "parity", "f": "json", **params}
    status, reply = ctx.http("GET", f"{ctx.base_url}/rest/{method}?{urllib.parse.urlencode(query)}", {})
    answer = reply.get("subsonic-response", {}) if isinstance(reply, dict) else {}
    return answer if status == 200 and answer.get("status") == "ok" else {}


def make_account(ctx: SiteContext) -> str:
    account = {"username": ctx.username, "password": ctx.password}
    status, _ = ctx.http("POST", f"{ctx.base_url}/auth/createAdmin", {}, account)
    if status != 200 or not _subsonic(ctx, "ping"):
        raise EnvError(f"Navidrome did not make the first user (HTTP {status})")
    _subsonic(ctx, "startScan")
    songs: dict[str, str] = {}
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline and len(songs) < 4:
        found = _subsonic(ctx, "search3", query="Parity Track", songCount="20").get("searchResult3", {}).get("song", [])
        songs = {song["title"]: song["id"] for song in found}
        time.sleep(0 if len(songs) >= 4 else 2)
    if len(songs) < 4:
        raise EnvError(f"Navidrome found {len(songs)} of the 4 songs; see: ./servers.sh logs {ctx.name}")
    made = _subsonic(ctx, "createPlaylist", name=PLAYLIST, songId=songs["Parity Track 1"]).get("playlist", {}).get("id")
    status, session = ctx.http("POST", f"{ctx.base_url}/auth/login", {}, account)
    token = session.get("token") if isinstance(session, dict) else None
    if not made or not token:
        raise EnvError(f"Navidrome did not make the playlist '{PLAYLIST}' (sign-in HTTP {status})")
    status, _ = ctx.http("PUT", f"{ctx.base_url}/api/playlist/{made}", {"X-ND-Authorization": f"Bearer {token}"},
                         {"id": made, "name": PLAYLIST, "public": True})
    stored = _subsonic(ctx, "getPlaylist", id=made).get("playlist", {})
    if stored.get("public") is not True or stored.get("songCount") != 1:
        raise EnvError(f"the playlist '{PLAYLIST}' is not public with one song (HTTP {status})")
    ctx.log(f"  made the account '{ctx.username}'; 4 songs are there, and the public playlist {PLAYLIST} holds the first")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["tempus-969"] = DockerSite(
    name="tempus-969", ready_path="/app/", first_start_s=300, make_account=make_account,
    sign_in="a server: the address http://10.0.2.2:12203, the user name 'tester' and the password",
)
