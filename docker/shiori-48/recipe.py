"""Account recipe for the shiori-48 server (Shiori 1.7.2): the test's account and three saved articles.

A new Shiori server has the well-known owner shiori / gopher; the recipe signs in with it, makes the test's account and saves the
three pages of adapter.py, whose text Shiori keeps. The probes go to adapter.py, which holds the account itself; the tool wants a
token, so it gets a random word nothing uses."""

import secrets
import time
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ARTICLES = ("tides", "piers", "lights")  # pages of adapter.py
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
    deadline = time.monotonic() + 60
    while ctx.http("GET", "http://127.0.0.1:13133/health", None)[0] != 200:  # adapter.py serves the articles
        if time.monotonic() > deadline:
            raise EnvError("the articles' own server does not answer")
        time.sleep(1)
    # One after the other, each with its text before the next: Shiori else fetches in the background, and two writes at a time lock its database.
    for page in ARTICLES:
        status, answer = ctx.http("POST", ctx.base_url.rstrip("/") + "/api/bookmarks", {"X-Session-Id": mine["session"]},
                                  {"url": f"http://articles.example:8000/{page}", "tags": [], "public": 0, "createArchive": False, "async": False})
        if status != 200:
            raise EnvError(f"Shiori did not save the article '{page}' (HTTP {status}: {str(answer)[:200]})")
    status, stored = ctx.http("GET", ctx.base_url.rstrip("/") + "/api/bookmarks", {"X-Session-Id": mine["session"]})
    kept = stored.get("bookmarks") or [] if status == 200 and isinstance(stored, dict) else []
    if len(kept) != len(ARTICLES) or not all(item.get("hasContent") for item in kept):
        raise EnvError(f"the articles are not as set up: {[(item.get('title'), item.get('hasContent')) for item in kept]}")
    ctx.log(f"  made the account '{ctx.username}' with the articles {', '.join(item['title'] for item in kept)}")
    return "unused-" + secrets.token_hex(8)


SITES["shiori-48"] = DockerSite(
    name="shiori-48", ready_path="/", first_start_s=120, make_account=make_account,
    sign_in="the server http://10.0.2.2:12133, the user name 'tester' and the password",
)
