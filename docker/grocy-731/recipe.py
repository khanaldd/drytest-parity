"""Account recipe for the grocy-731 server (grocy 3.3.2, linuxserver image).

The account is made as for grocy-758 (the image's admin is renamed to the test account, which gets an API key). Then the
report's setup, "you must have at least two shopping lists defined": grocy starts with one, 'Shopping list' (id 1), and the
recipe adds 'Weekend'. The product form also needs a location and a unit: grocy starts with the location 'Fridge' and the
units 'Piece' and 'Pack'; the recipe adds the location 'Pantry', as in the crawl's proof. No product, nothing on a list.
"""

import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _names(ctx: SiteContext, key: str, entity: str) -> dict[str, str]:
    status, found = ctx.http("GET", f"{ctx.base_url}/api/objects/{entity}", {"GROCY-API-KEY": key})
    if status != 200 or not isinstance(found, list):
        raise EnvError(f"grocy did not list its {entity} (HTTP {status})")
    return {str(item.get("name")): str(item.get("id")) for item in found}


def _seed(ctx: SiteContext, key: str) -> None:
    lists = _names(ctx, key, "shopping_lists")
    if list(lists.values()) != ["1"] or _names(ctx, key, "products"):
        raise EnvError(f"grocy is not new: lists {sorted(lists)} (./servers.sh reset {ctx.name})")
    for entity, name in (("shopping_lists", "Weekend"), ("locations", "Pantry")):
        status, answer = ctx.http("POST", f"{ctx.base_url}/api/objects/{entity}", {"GROCY-API-KEY": key}, {"name": name})
        if status != 200:
            raise EnvError(f"grocy did not make '{name}' in {entity} (HTTP {status}: {answer})")
    lists, units = _names(ctx, key, "shopping_lists"), _names(ctx, key, "quantity_units")
    if len(lists) != 2 or "Weekend" not in lists or "Piece" not in units:
        raise EnvError(f"grocy's starting state is not as expected: lists {sorted(lists)}, units {sorted(units)}")
    ctx.log(f"  the shopping lists {' and '.join(sorted(lists))} are there, both empty; locations "
            f"{', '.join(sorted(_names(ctx, key, 'locations')))}; units {', '.join(sorted(units))}; no product")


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
    _seed(ctx, key)
    return key


SITES["grocy-731"] = DockerSite(
    name="grocy-731", ready_path="/", first_start_s=300, make_account=_account,
    sign_in="the server address, and the API key (shown on the website under 'Manage API keys') or the user name and password",
    notes="starts with the shopping lists 'Shopping list' and 'Weekend', the locations Fridge and Pantry, and no product",
)
