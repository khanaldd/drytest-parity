"""Account recipe for the grocy-959 server (grocy 3.3.2, linuxserver image).

The account is made as for grocy-731 (the image's admin is renamed to the test account, which gets an API key).
Then the report's starting state: the product 'Proof959' with 2 pieces in stock at 'Fridge', whose default
location is then deleted, so the product has no default location. That is the state the proof of 2026-12-30
seeded by API before the app crashed 3 of 3 in the consume form.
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
    if _names(ctx, key, "products"):
        raise EnvError(f"grocy is not new: products {sorted(_names(ctx, key, 'products'))} (./servers.sh reset {ctx.name})")
    for name in ("Pantry", "ProofLoc"):
        status, answer = ctx.http("POST", f"{ctx.base_url}/api/objects/locations", {"GROCY-API-KEY": key}, {"name": name})
        if status != 200:
            raise EnvError(f"grocy did not make location '{name}' (HTTP {status}: {answer})")
    locations, units = _names(ctx, key, "locations"), _names(ctx, key, "quantity_units")
    if "Fridge" not in locations or "Piece" not in units:
        raise EnvError(f"grocy's starting state is not as expected: locations {sorted(locations)}, units {sorted(units)}")
    status, answer = ctx.http("POST", f"{ctx.base_url}/api/objects/products", {"GROCY-API-KEY": key},
                              {"name": "Proof959", "location_id": int(locations["ProofLoc"]),
                               "qu_id_purchase": int(units["Piece"]), "qu_id_stock": int(units["Piece"]),
                               "qu_factor_purchase_to_stock": 1})
    if status != 200 or not isinstance(answer, dict) or "created_object_id" not in answer:
        raise EnvError(f"grocy did not make product Proof959 (HTTP {status}: {answer})")
    product_id = answer["created_object_id"]
    status, answer = ctx.http("POST", f"{ctx.base_url}/api/stock/products/{product_id}/add", {"GROCY-API-KEY": key},
                              {"amount": 2, "best_before_date": "2999-12-31", "location_id": int(locations["Fridge"])})
    if status != 200:
        raise EnvError(f"grocy did not add stock for Proof959 (HTTP {status}: {answer})")
    status, answer = ctx.http("DELETE", f"{ctx.base_url}/api/objects/locations/{locations['ProofLoc']}",
                              {"GROCY-API-KEY": key})
    if status != 200:
        raise EnvError(f"grocy did not delete the default location of Proof959 (HTTP {status}: {answer})")
    ctx.log("  product Proof959 is there with 2 pieces at Fridge and no default location; "
            f"locations {', '.join(sorted(_names(ctx, key, 'locations')))}; units {', '.join(sorted(units))}")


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


SITES["grocy-959"] = DockerSite(
    name="grocy-959", ready_path="/", first_start_s=300, make_account=_account,
    sign_in="the server address, and the API key (shown on the website under 'Manage API keys') or the user name and password",
    notes="starts with product Proof959, 2 pieces at Fridge, no default location",
)
