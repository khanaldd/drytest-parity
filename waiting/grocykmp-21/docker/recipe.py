"""Account recipe for the grocykmp-21 server (grocy 4.5.0, linuxserver image).

The account and its API key are made as for grocy-758. grocy brings its own units (Piece, Pack) and the location Fridge; there is no
product and the shopping list is empty."""

import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _api_key(ctx: SiteContext) -> str:
    def session() -> urllib.request.OpenerDirector:
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def login(user: str, password: str) -> urllib.request.OpenerDirector:
        opener = session()
        data = urllib.parse.urlencode({"username": user, "password": password}).encode("utf-8")
        try:
            opener.open(urllib.request.Request(ctx.base_url + "/login", data=data), timeout=60).read()
        except (urllib.error.URLError, OSError) as exc:
            raise EnvError(f"grocy login as '{user}' failed: {exc}") from exc
        return opener

    first = login("admin", "admin")
    body = json.dumps({"username": ctx.username, "password": ctx.password, "first_name": "", "last_name": "",
                       "picture_file_name": ""}).encode("utf-8")
    request = urllib.request.Request(ctx.base_url + "/api/users/1", data=body, method="PUT",
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        first.open(request, timeout=60).read()
    except (urllib.error.URLError, OSError) as exc:
        raise EnvError(f"grocy refused to rename the default admin user (is the server new?): {exc}") from exc
    opener = login(ctx.username, ctx.password)
    try:
        opener.open(ctx.base_url + "/manageapikeys/new", timeout=60).read()
        page = opener.open(ctx.base_url + "/manageapikeys", timeout=60).read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as exc:
        raise EnvError(f"grocy did not make an API key: {exc}") from exc
    keys = re.findall(r'data-apikey-key="([A-Za-z0-9]{20,})"', page)
    if not keys:
        raise EnvError("grocy's API key page lists no key")
    return keys[-1]


def _account(ctx: SiteContext) -> str:
    key = _api_key(ctx)
    status, products = ctx.http("GET", ctx.base_url + "/api/objects/products", {"GROCY-API-KEY": key})
    if status != 200 or products:
        raise EnvError(f"grocy does not start without products (HTTP {status}: {str(products)[:200]})")
    ctx.log("  the account has an API key; no product is stored")
    return key


SITES["grocykmp-21"] = DockerSite(
    name="grocykmp-21", ready_path="/", first_start_s=300, make_account=_account,
    sign_in="own server, set up by hand: HTTP, the address 10.0.2.2:14320 and the API key",
)
