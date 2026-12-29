"""Start state of the tremotesf-292 server (Transmission 4.0.5): its alternative speed limits off and at 50 kB/s each.

They are the values of a new server; the crawl repository's proof (harness/prove_tremotesf292.py) had them on, with 60 for the
upload. The timetable for them is off, or it would switch them by itself. Peer search is off.
The server has no account; the tool wants a token, so it gets a random word nothing uses."""

import json
import secrets
import time
import urllib.error
import urllib.request
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

START = {"alt-speed-enabled": False, "alt-speed-down": 50, "alt-speed-up": 50, "alt-speed-time-enabled": False}


def ask(ctx: SiteContext, method: str, arguments: dict[str, Any]) -> dict[str, Any]:
    url = ctx.base_url.rstrip("/") + "/transmission/rpc"
    body = json.dumps({"method": method, "arguments": arguments}).encode()
    session = ""
    for _ in range(30):
        request = urllib.request.Request(url, body, {"Content-Type": "application/json", "X-Transmission-Session-Id": session})
        try:
            with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
                answer = json.loads(reply.read())
        except urllib.error.HTTPError as error:
            if error.code != 409:
                raise EnvError(f"Transmission refused {method}: HTTP {error.code}") from error
            session = error.headers.get("X-Transmission-Session-Id") or ""  # the first answer gives the id
            continue
        except (OSError, ValueError):
            time.sleep(2)  # the server still starts
            continue
        if answer.get("result") != "success":
            raise EnvError(f"Transmission refused {method}: {answer.get('result')}")
        return answer["arguments"]
    raise EnvError(f"Transmission did not answer {method}")


def make_account(ctx: SiteContext) -> str:
    ask(ctx, "session-set", {**START, "dht-enabled": False, "pex-enabled": False, "lpd-enabled": False})
    stored = ask(ctx, "session-get", {})
    if any(stored.get(key) != value for key, value in START.items()):
        raise EnvError("Transmission did not keep the limits of the start state")
    if ask(ctx, "torrent-get", {"fields": ["id"]})["torrents"]:
        raise EnvError(f"the server already has a torrent; ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log("  the alternative speed limits are off, 50 kB/s each way; no torrent is there")
    return "unused-" + secrets.token_hex(8)


SITES["tremotesf-292"] = DockerSite(
    name="tremotesf-292", ready_path="/transmission/web/", first_start_s=180, make_account=make_account,
    sign_in="the address 10.0.2.2 and the port 17720; no user name and no password",
)
