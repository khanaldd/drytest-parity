"""Account recipe for the shiori-53 server (Shiori 1.8.0): the test's account, made with the server's first one.

A new Shiori server has the well-known owner shiori / gopher; the recipe signs in with it and makes the test's account. The probes go to
adapter.py, which holds the account itself; the tool wants a token, so it gets a random word nothing uses."""

import secrets
import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER = "http://127.0.0.1:18140"
FIRST = {"username": "shiori", "password": "gopher"}  # the factory account of every new server, no secret


def _sign_in(ctx: SiteContext, account: dict[str, str]) -> str:
    """The token of a sign-in, or ''. Version 1.8 gives it without the 'message' around it that 1.7 had."""
    status, answer = ctx.http("POST", ctx.base_url.rstrip("/") + "/api/v1/auth/login", None, {**account, "remember_me": True})
    if status != 200 or not isinstance(answer, dict):
        return ""
    inner = answer.get("message")
    return str((inner if isinstance(inner, dict) else answer).get("token") or "")


def make_account(ctx: SiteContext) -> str:
    owner = ""
    deadline = time.monotonic() + 90
    while not owner and time.monotonic() < deadline:
        owner = _sign_in(ctx, FIRST)
        time.sleep(0 if owner else 2)
    if not owner:
        raise EnvError(f"Shiori's first account does not work; ./servers.sh reset {ctx.name} starts it from nothing")
    account = {"username": ctx.username, "password": ctx.password}
    status, answer = ctx.http("POST", ctx.base_url.rstrip("/") + "/api/v1/accounts", {"Authorization": f"Bearer {owner}"}, {**account, "owner": True})
    if not _sign_in(ctx, account):
        raise EnvError(f"Shiori did not make the account '{ctx.username}' (HTTP {status}: {str(answer)[:200]})")
    ctx.wait_for(ADAPTER + "/health", 120)
    status, stored = ctx.http("GET", ADAPTER + "/bookmarks", {})
    if status != 200 or stored != []:
        raise EnvError(f"Shiori does not start without bookmarks (HTTP {status}: {str(stored)[:200]})")
    ctx.log(f"  made the account '{ctx.username}'; no bookmark is stored")
    return "unused-" + secrets.token_hex(8)


SITES["shiori-53"] = DockerSite(
    name="shiori-53", ready_path="/", first_start_s=120, make_account=make_account,
    sign_in="the server http://10.0.2.2:17640, the user name 'tester' and the password",
)
