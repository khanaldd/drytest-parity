"""Account recipe for the grocy-758 server (grocy v4.0.2, linuxserver image).

The account is made as for grocy-416: a fresh grocy has the user 'admin' with the password 'admin'. The recipe (no
browser) signs in with that through the login form, renames the user to the test account and gives it the generated
password (PUT /api/users/1), signs in again, and lets grocy make an API key for it (GET /manageapikeys/new); the key is
read from the key list. The tool sends it in the single header GROCY-API-KEY.

Then it adds the reporter's general unit setup (Grocy Android #758, "in my general unit configuration, I have
configured ... two units: Kilogramme and Gramme ... with the expected 1:1000 conversion"): the units 'Gramme' and
'Kilogramme', made in that order so that Gramme has the lower id, as in the report (Gramme 5, Kilogramme 12), and the
general conversion 1 Kilogramme = 1000 Grammes. grocy 4.0.2 then stores the inverse, 1 Gramme = 0.001 Kilogramme, by
itself (making it as well is refused: "QU conversion already exists"); the recipe checks that it is there. This is the
starting state the report describes, not part of the task, so it is made once with the server.

grocy creates its database on the first request to '/', which is why ready_path is '/'."""

import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

UNITS = (("Gramme", "Grammes"), ("Kilogramme", "Kilogrammes"))  # in this order: Gramme gets the lower id
CONVERSION = ("Kilogramme", "Gramme", 1000)  # grocy adds the inverse itself
INVERSE = ("Gramme", "Kilogramme", 0.001)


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
    ctx.log(f"  seeded the units Gramme (id {ids['Gramme']}) and Kilogramme (id {ids['Kilogramme']}) "
                 f"and the general conversions 1 Kilogramme = 1000 Grammes, 1 Gramme = 0.001 Kilogramme")
    return ids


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
    return key


SITES["grocy-758"] = DockerSite(
    name="grocy-758", ready_path="/", first_start_s=300, make_account=_account,
    sign_in="the server address, and the API key (shown on the website under 'Manage API keys') or the user name and password",
    notes="starts with the units Gramme and Kilogramme and the general conversion 1 Kilogramme = 1000 Grammes",
)
