"""Account recipe for the shiori-49 server (Shiori 1.7.2): the test's account, made with the server's first one.

A new Shiori server has the well-known owner shiori / gopher; as in the crawl repository's proof (harness/prove_shiori49.py) the
recipe signs in with it and makes the test's account. The probes go to adapter.py, which holds the account itself; the tool wants a
token, so it gets a random word nothing uses."""

import secrets
import time
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

FIRST = {"username": "shiori", "password": "gopher"}  # the factory account of every new server, no secret


def _sign_in(ctx: SiteContext, account: dict[str, str]) -> dict[str, Any]:
    status, answer = ctx.http("POST", ctx.base_url.rstrip("/") + "/api/v1/auth/login", None, {**account, "remember_me": True})
    message = answer.get("message") if status == 200 and isinstance(answer, dict) else None
    return message if isinstance(message, dict) else {}


def make_account(ctx: SiteContext) -> str:
    owner: dict[str, Any] = {}
    deadline = time.monotonic() + 90
    while not owner and time.monotonic() < deadline:
        owner = _sign_in(ctx, FIRST)
        time.sleep(0 if owner else 2)
    if not owner:
        raise EnvError(f"Shiori's first account does not work; ./servers.sh reset {ctx.name} starts it from nothing")
    account = {"username": ctx.username, "password": ctx.password}
    status, answer = ctx.http("POST", ctx.base_url.rstrip("/") + "/api/accounts", {"X-Session-Id": owner["session"]}, {**account, "owner": True})
    mine = _sign_in(ctx, account)
    if not mine:
        raise EnvError(f"Shiori did not make the account '{ctx.username}' (HTTP {status}: {str(answer)[:200]})")
    status, stored = ctx.http("GET", ctx.base_url.rstrip("/") + "/api/bookmarks", {"X-Session-Id": mine["session"]})
    if status != 200 or not isinstance(stored, dict) or stored.get("bookmarks"):
        raise EnvError(f"Shiori does not start without bookmarks (HTTP {status})")
    ctx.log(f"  made the account '{ctx.username}'; no bookmark is stored")
    return "unused-" + secrets.token_hex(8)


SITES["shiori-49"] = DockerSite(
    name="shiori-49", ready_path="/", first_start_s=120, make_account=make_account,
    sign_in="the server http://10.0.2.2:12131, the user name 'tester' and the password",
)
