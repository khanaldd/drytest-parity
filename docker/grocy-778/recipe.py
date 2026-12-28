"""Account recipe for the grocy-778 server (grocy v4.0.3, linuxserver image).

The account is made as for grocy-416 and grocy-758: a fresh grocy has the user 'admin' with the password
'admin'. The recipe (no browser) signs in with that through the login form, renames the user to the test
account and gives it the generated password (PUT /api/users/1), signs in again, and lets grocy make an API
key for it (GET /manageapikeys/new); the key is read from the key list. The tool sends it in the single
header GROCY-API-KEY.

Then it adds the reporter's unit setup (Grocy Android #778: a conversion between purchase and stock units
of 3000, "3ltr purchase to 3000ml stock"): the units 'Litre' and 'Millilitre', made in that order, and the
general conversion 1 Litre = 1000 Millilitres. grocy 4.0.3 then stores the inverse, 1 Millilitre = 0.001
Litre, by itself (making it as well is refused: "QU conversion already exists"); the recipe checks that it
is there. It also makes the location 'Fridge' if the server does not already have one, and sets the two
server settings the report names: stock_decimal_places_prices_input = 6 and
stock_decimal_places_prices_display = 2.

The settings are server settings, not app settings: grocy exposes them only as GET /api/system/config
(read-only) and through the web settings page /stocksettings, so the recipe sets them by posting that
settings form with the signed-in session. UNVERIFIED: the exact form fields of /stocksettings were not
read; if the form post does not set them, the fallback is to set the two values in the server's SQLite
database (system_config table) with `docker compose exec`. This is the one build risk for this entry.

This is the starting state the report describes, not part of the task, so it is made once with the server.

grocy creates its database on the first request to '/', which is why ready_path is '/'.
"""

import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

UNITS = (("Litre", "Litres"), ("Millilitre", "Millilitres"))  # in this order: Litre gets the lower id
CONVERSION = ("Litre", "Millilitre", 1000)  # grocy adds the inverse itself
INVERSE = ("Millilitre", "Litre", 0.001)


def seed_units(ctx: SiteContext, key: str) -> dict[str, int]:
    """Make the report's units and general conversions; returns {unit name: id}. Refuses a server that has them."""
    headers = {"GROCY-API-KEY": key}
    status, units = ctx.http("GET", ctx.base_url + "/api/objects/quantity_units", headers)
    if status != 200 or not isinstance(units, list):
        raise EnvError(f"grocy did not list its quantity units (HTTP {status})")
    names = {unit.get("name") for unit in units if isinstance(unit, dict)}
    clash = sorted(names & {name for name, _plural in UNITS})
    if clash:
        raise EnvError(f"grocy already has the unit(s) {', '.join(clash)}: the seed needs a new server "
                       f"(./servers.sh reset {ctx.name})")
    ids: dict[str, int] = {}
    for name, plural in UNITS:
        status, answer = ctx.http("POST", ctx.base_url + "/api/objects/quantity_units", headers,
                                  {"name": name, "name_plural": plural})
        if status != 200 or not isinstance(answer, dict) or "created_object_id" not in answer:
            raise EnvError(f"grocy did not make the unit '{name}' (HTTP {status}: {answer})")
        ids[name] = int(answer["created_object_id"])
    source, target, factor = CONVERSION
    body = {"from_qu_id": ids[source], "to_qu_id": ids[target], "factor": factor}
    status, answer = ctx.http("POST", ctx.base_url + "/api/objects/quantity_unit_conversions", headers, body)
    if status != 200:
        raise EnvError(f"grocy did not make the conversion {source} -> {target} (HTTP {status}: {answer})")
    status, conversions = ctx.http("GET", ctx.base_url + "/api/objects/quantity_unit_conversions", headers)
    source, target, factor = INVERSE
    found = [item for item in conversions or [] if isinstance(item, dict)
             and str(item.get("from_qu_id")) == str(ids[source]) and str(item.get("to_qu_id")) == str(ids[target])
             and not item.get("product_id")]
    if status != 200 or len(found) != 1 or abs(float(found[0].get("factor", 0)) - factor) > 1e-9:
        raise EnvError(f"grocy did not store the inverse conversion 1 {source} = {factor} {target} (HTTP {status}: "
                       f"{found or conversions})")
    ctx.log(f"  seeded the units Litre (id {ids['Litre']}) and Millilitre (id {ids['Millilitre']}) "
            f"and the general conversions 1 Litre = 1000 Millilitres, 1 Millilitre = 0.001 Litre")
    return ids


def seed_location(ctx: SiteContext, key: str) -> None:
    """Make the location 'Fridge' if the server does not already have one."""
    headers = {"GROCY-API-KEY": key}
    status, locations = ctx.http("GET", ctx.base_url + "/api/objects/locations", headers)
    if status != 200 or not isinstance(locations, list):
        raise EnvError(f"grocy did not list its locations (HTTP {status})")
    if any(isinstance(loc, dict) and loc.get("name") == "Fridge" for loc in locations):
        ctx.log("  location 'Fridge' already exists")
        return
    status, answer = ctx.http("POST", ctx.base_url + "/api/objects/locations", headers,
                              {"name": "Fridge", "description": "", "active": 1})
    if status != 200 or not isinstance(answer, dict) or "created_object_id" not in answer:
        raise EnvError(f"grocy did not make the location 'Fridge' (HTTP {status}: {answer})")
    ctx.log("  seeded the location 'Fridge'")


SETTINGS = {"stock_decimal_places_prices_input": 6, "stock_decimal_places_prices_display": 2}


def seed_settings(ctx: SiteContext, key: str) -> None:
    """Set the report's decimal-places settings (input 6, display 2).

    They are Grocy's user settings (the settings page of the signed-in user), which its API writes: PUT
    /api/user/settings/<key> with {"value": ...}, and GET /api/user/settings reads them back. (The crawler's draft
    looked in the server config, which is read-only and holds other things; 2026-12-09.)
    """
    headers = {"GROCY-API-KEY": key}
    for name, value in SETTINGS.items():
        status, answer = ctx.http("PUT", ctx.base_url + f"/api/user/settings/{name}", headers, {"value": value})
        if status not in (200, 204):
            raise EnvError(f"grocy did not take the setting {name}={value} (HTTP {status}: {answer})")
    status, stored = ctx.http("GET", ctx.base_url + "/api/user/settings", headers)
    if status != 200 or not isinstance(stored, dict) or any(str(stored.get(n)) != str(v) for n, v in SETTINGS.items()):
        raise EnvError("grocy-778: the decimal-places settings are not stored as 6 (input) / 2 (display): "
                       f"{ {n: (stored or {}).get(n) for n in SETTINGS} if isinstance(stored, dict) else stored}")
    ctx.log("  set the user settings stock_decimal_places_prices_input = 6 and stock_decimal_places_prices_display = 2")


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
    seed_units(ctx, key)
    seed_location(ctx, key)
    seed_settings(ctx, key)
    return key


SITES["grocy-778"] = DockerSite(
    name="grocy-778", ready_path="/", first_start_s=300, make_account=_account,
    sign_in="the server address, and the API key (shown on the website under 'Manage API keys') or the user name and password",
    notes="starts with the units Litre and Millilitre, the general conversion 1 Litre = 1000 Millilitres, the location 'Fridge', and the settings stock_decimal_places_prices_input = 6 and stock_decimal_places_prices_display = 2",
)
