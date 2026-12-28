"""Account recipe for the ultrasonic-528 server (Navidrome 0.43.0).

A new Navidrome has no user; its first-run form makes the first admin (POST /app/createAdmin, what the web UI's
"Create Admin" sends). The recipe makes the test account that way, starts a library scan and waits until both albums
of the site's music library are there. The 'token' is the HTTP Basic value base64(user:password); the probes go to the
adapter (adapter.py), which holds the account itself."""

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


def _account(ctx: SiteContext) -> str:
    if not _subsonic(ctx, "ping"):
        # Navidrome 0.43.0 routes the first-run form to /app/createAdmin (checked 2026-12-08; /auth/createAdmin is 405).
        status, _ = ctx.http("POST", f"{ctx.base_url}/app/createAdmin", {},
                             {"username": ctx.username, "password": ctx.password})
        if status != 200 or not _subsonic(ctx, "ping"):
            raise EnvError(f"Navidrome did not make the first admin (HTTP {status})")
    _subsonic(ctx, "startScan")
    deadline = time.monotonic() + 300
    albums: list = []
    while time.monotonic() < deadline:
        albums = _subsonic(ctx, "getAlbumList2", type="alphabeticalByName").get("albumList2", {}).get("album", [])
        if len(albums) >= 2:
            break
        time.sleep(3)
    if len(albums) < 2:
        raise EnvError(f"Navidrome found {len(albums)} of the 2 albums; see: ./servers.sh logs ultrasonic-528")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["ultrasonic-528"] = DockerSite(
    name="ultrasonic-528", ready_path="/app/", first_start_s=600, make_account=_account,
    sign_in="a Subsonic server: the address http://10.0.2.2:9236, the user name and the password",
)
