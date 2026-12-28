"""Start state of the squeezer-694 server (Logitech Media Server 8.2.0): one connected player without alarms.

A new server opens its web page with a wizard; the pref wizardDone is what its last page stores. The server has no account;
the tool wants a token, so it gets a random word nothing uses."""

import json
import secrets
import time
import urllib.request
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def ask(base_url: str, player: str, *words: str) -> dict[str, Any]:
    body = json.dumps({"id": 1, "method": "slim.request", "params": [player, list(words)]}).encode()
    request = urllib.request.Request(base_url.rstrip("/") + "/jsonrpc.js", body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
            return json.loads(reply.read()).get("result", {})
    except (OSError, ValueError) as error:
        raise EnvError(f"the media server did not answer {words[0]}: {error}") from error


def make_account(ctx: SiteContext) -> str:
    ask(ctx.base_url, "", "pref", "wizardDone", "1")
    for _ in range(90):
        players = ask(ctx.base_url, "", "players", "0", "10").get("players_loop", [])
        if players:
            break
        time.sleep(2)
    else:
        raise EnvError("no player connected to the media server within 3 minutes")
    if ask(ctx.base_url, players[0]["playerid"], "alarms", "0", "10", "filter:all").get("count"):
        raise EnvError(f"the player already has an alarm; ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  the player {players[0].get('name')} is connected and has no alarm")
    return "unused-" + secrets.token_hex(8)


SITES["squeezer-694"] = DockerSite(
    name="squeezer-694", ready_path="/", first_start_s=240, make_account=make_account,
    sign_in="the server address 10.0.2.2:12805; no user name and no password",
)
