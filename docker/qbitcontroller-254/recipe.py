"""Account recipe for the qbitcontroller-254 server (qBittorrent 4.6.7): the account, and the start state of the report.

From 4.6.1 on a new server has a random first password. first-start.sh lets the project's own network in without one, once; the
recipe sets the test's name and password and turns that off in the same call. As in the crawl repository's proof
(harness/prove_qbitcontroller254.py): RSS and its automatic downloads are on, there is one feed and the category parity-cat, and no
RSS rule. The check of the Host header is off, because the phone and the probes reach the server under other names. Peer search
is off. The tool wants a token, so it gets a random word nothing uses."""

import http.cookiejar
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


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

    ask("/app/setPreferences", {"json": json.dumps({
        "rss_processing_enabled": True, "rss_auto_downloading_enabled": True, "save_path": "/downloads/",
        "web_ui_host_header_validation_enabled": False, "web_ui_csrf_protection_enabled": False,
        "dht": False, "pex": False, "lsd": False, "bypass_auth_subnet_whitelist_enabled": False,
        "web_ui_username": ctx.username, "web_ui_password": ctx.password})})
    time.sleep(1)
    if "Ok" not in ask("/auth/login", {"username": ctx.username, "password": ctx.password}):
        raise EnvError(f"qBittorrent did not take the account '{ctx.username}'")
    ask("/torrents/createCategory", {"category": "parity-cat", "savePath": "/downloads/parity-cat"})
    ask("/rss/addFeed", {"url": "http://adapter:8000/feed.xml", "path": "Parity Feed"})
    stored = json.loads(ask("/app/preferences"))
    if (stored.get("rss_processing_enabled") is not True or stored.get("bypass_auth_subnet_whitelist_enabled") is not False
            or list(json.loads(ask("/rss/items"))) != ["Parity Feed"] or json.loads(ask("/rss/rules"))):
        raise EnvError("qBittorrent did not keep the start state, or it already has an RSS rule")
    ctx.log(f"  made the account '{ctx.username}'; one RSS feed and one category are there, and no RSS rule")
    return "unused-" + secrets.token_hex(8)


SITES["qbitcontroller-254"] = DockerSite(
    name="qbitcontroller-254", ready_path="/", first_start_s=180, make_account=make_account,
    sign_in="the URL http://10.0.2.2:12200, the username 'tester' and the password",
)
