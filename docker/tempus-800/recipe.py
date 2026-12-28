"""Account recipe for the tempus-800 server (Navidrome 0.63.2): the first user and the music, and no playlist.

As in the crawl repository's proof (harness/prove_tempus800.py): four songs, and the playlist is made by whoever does the task (step 0
of the report). The 'token' is the HTTP Basic value of the account; the probes go to adapter.py, which holds the account itself."""

import base64
import hashlib
import secrets
import time
import urllib.parse

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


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
    if _subsonic(ctx, "getPlaylists").get("playlists", {}).get("playlist"):
        raise EnvError(f"the server already has a playlist; ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  made the account '{ctx.username}'; 4 songs are there, and no playlist")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["tempus-800"] = DockerSite(
    name="tempus-800", ready_path="/app/", first_start_s=300, make_account=make_account,
    sign_in="a server: the address http://10.0.2.2:12201, the user name 'tester' and the password",
)
