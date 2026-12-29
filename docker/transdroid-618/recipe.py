"""Account recipe for the transdroid-618 server (qBittorrent 4.4.5): the account, and no torrent.

Up to 4.6.0 a new server has the well-known first account admin / adminadmin; the recipe gives it the test's name and password.
The check of the Host header is off, because the phone and the probes reach the server under other names, and so is the one of the
page a request comes from, as in the crawl repository's proof (harness/prove_transdroid618.py). Peer search is off. The tool wants
a token, so it gets a random word nothing uses."""

import http.cookiejar
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

FIRST = {"username": "admin", "password": "adminadmin"}  # the factory account of every new 4.4.5 server, no secret


def make_account(ctx: SiteContext) -> str:
    base = ctx.base_url.rstrip("/")
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def ask(path: str, fields: dict[str, str] | None = None) -> str:
        data = None if fields is None else urllib.parse.urlencode(fields).encode()
        request = urllib.request.Request(f"{base}/api/v2{path}", data, {"Referer": base + "/", "Origin": base})
        try:
            with opener.open(request, timeout=30) as reply:
                return reply.read().decode("utf-8", "replace")
        except (OSError, urllib.error.HTTPError) as error:
            raise EnvError(f"qBittorrent refused {path}: {error}") from error

    if "Ok" not in ask("/auth/login", FIRST):
        raise EnvError(f"qBittorrent's first account does not work; ./servers.sh reset {ctx.name} starts it from nothing")
    ask("/app/setPreferences", {"json": json.dumps({
        "save_path": "/downloads/", "web_ui_host_header_validation_enabled": False, "web_ui_csrf_protection_enabled": False,
        "dht": False, "pex": False, "lsd": False, "web_ui_username": ctx.username, "web_ui_password": ctx.password})})
    time.sleep(1)
    if "Ok" not in ask("/auth/login", {"username": ctx.username, "password": ctx.password}):
        raise EnvError(f"qBittorrent did not take the account '{ctx.username}'")
    if json.loads(ask("/app/preferences")).get("dht") is not False or json.loads(ask("/torrents/info")):
        raise EnvError("qBittorrent did not keep the settings of the start state, or it already has a torrent")
    ctx.log(f"  made the account '{ctx.username}'; no torrent is there")
    return "unused-" + secrets.token_hex(8)


SITES["transdroid-618"] = DockerSite(
    name="transdroid-618", ready_path="/", first_start_s=180, make_account=make_account,
    sign_in="the type qBittorrent, the host 10.0.2.2, the port 17740, the username 'tester' and the password",
)
