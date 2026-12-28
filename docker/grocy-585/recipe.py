"""Account recipe for the grocy-585 server (grocy 3.3.1, linuxserver image).

The account and its API key are made as for grocy-758. Then the state the report starts from: the units Gramme and Kilogramme with
1 Kilogramme = 1000 Grammes, and the product 'Langkornreis' that is kept in Kilogrammes. No recipe is stored."""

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
    headers = {"GROCY-API-KEY": key}

    def add(kind: str, body: dict[str, object]) -> int:
        status, answer = ctx.http("POST", f"{ctx.base_url}/api/objects/{kind}", headers, body)
        if status != 200 or not isinstance(answer, dict) or "created_object_id" not in answer:
            raise EnvError(f"grocy did not make an entry of {kind} (HTTP {status}: {str(answer)[:200]})")
        return int(answer["created_object_id"])

    gramme = add("quantity_units", {"name": "Gramme", "name_plural": "Grammes"})
    kilo = add("quantity_units", {"name": "Kilogramme", "name_plural": "Kilogrammes"})
    add("quantity_unit_conversions", {"from_qu_id": kilo, "to_qu_id": gramme, "factor": 1000})
    status, places = ctx.http("GET", ctx.base_url + "/api/objects/locations", headers)
    if status != 200 or not places:
        raise EnvError(f"grocy did not list its locations (HTTP {status})")
    add("products", {"name": "Langkornreis", "location_id": places[0]["id"], "qu_id_purchase": kilo, "qu_id_stock": kilo,
                     "qu_factor_purchase_to_stock": 1})
    status, recipes = ctx.http("GET", ctx.base_url + "/api/objects/recipes_pos", headers)
    if status != 200 or recipes:
        raise EnvError(f"grocy does not start without ingredients (HTTP {status}: {str(recipes)[:200]})")
    ctx.log(f"  the units Gramme (id {gramme}) and Kilogramme (id {kilo}, 1000 Grammes) and the product Langkornreis are there, no recipe")
    return key


SITES["grocy-585"] = DockerSite(
    name="grocy-585", ready_path="/", first_start_s=300, make_account=_account,
    sign_in="the server address, and the API key (shown on the website under 'Manage API keys') or the user name and password",
)
