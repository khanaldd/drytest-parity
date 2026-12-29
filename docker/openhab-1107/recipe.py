"""Start state of the openhab-1107 server (openHAB 2.4.0): the report's temperature setpoint at 70 degrees Fahrenheit.

The item, its thermostat and the sitemap are files (docker/openhab-1107/seed), those of the crawl repository's proof: the item is linked to
a made-up Nest thermostat and kept in Celsius, the sitemap shows it in Fahrenheit. openHAB answers long before it has read them and has put
its add-ons in, so the recipe waits for all of them. The server has no account; the tool wants a token, so it gets a random word nothing
uses."""

import json
import secrets
import time
import urllib.error
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ITEM = "/rest/items/Thermostat_Setpoint"
THING = "/rest/things/nest:thermostat:parity_account:parity_thermostat"
START = "21.111111 °C"  # 70 °F


def _call(url: str, state: str | None = None) -> tuple[int, str]:
    request = urllib.request.Request(url, None if state is None else state.encode("utf-8"),
                                     {"Content-Type": "text/plain; charset=utf-8", "Accept": "*/*"}, method="GET" if state is None else "PUT")
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
            return reply.status, reply.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, ""
    except OSError:
        return 0, ""


def make_account(ctx: SiteContext) -> str:
    base = ctx.base_url.rstrip("/")
    # The channel is what gives the item its unit: without it the proof's app with the bug stored the right value.
    wanted = {ITEM: "Thermostat_Setpoint", "/rest/sitemaps/parity": "Setpoint", "/basicui/app?sitemap=parity": "Setpoint", THING: "set_point"}
    missing: list[str] = []
    for _ in range(300):
        answers = {path: _call(base + path) for path in wanted}
        missing = [path for path, (status, body) in answers.items() if status != 200 or wanted[path] not in body]
        if not missing:
            break
        time.sleep(3)
    else:
        raise EnvError(f"openHAB did not offer {', '.join(missing)} within 15 minutes")
    kept = 0
    for _ in range(60):
        state = str(json.loads(_call(base + ITEM)[1] or "{}").get("state"))
        kept = kept + 1 if state == START else 0
        if kept == 3:  # it stays: the add-on that has just started does not put its own state in its place
            ctx.log("  the sitemap Parity is there and its Setpoint is at 70 °F")
            return "unused-" + secrets.token_hex(8)
        if state != START:
            _call(base + ITEM + "/state", START)
        time.sleep(2)
    raise EnvError(f"openHAB did not keep the state {START} for Thermostat_Setpoint")


SITES["openhab-1107"] = DockerSite(
    name="openhab-1107", ready_path="/rest/", first_start_s=900, make_account=make_account,
    sign_in="the local server address http://10.0.2.2:17630; no user name and no password",
)
