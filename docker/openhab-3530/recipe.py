"""Start state of the openhab-3530 server (openHAB 4.1.0): the report's item with the state 0, and its sitemap in Basic UI.

The item and the sitemap are files (docker/openhab-3530/seed). openHAB answers long before it has read them and before its
Basic UI is loaded, so the recipe waits for both. The server has no account; the tool wants a token, so it gets a random word
nothing uses."""

import json
import secrets
import time
import urllib.error
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _call(url: str, state: str | None = None) -> tuple[int, str]:
    request = urllib.request.Request(url, None if state is None else state.encode(), {"Content-Type": "text/plain"},
                                     method="GET" if state is None else "PUT")
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
            return reply.status, reply.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, ""
    except OSError:
        return 0, ""


def make_account(ctx: SiteContext) -> str:
    base, wanted = ctx.base_url.rstrip("/"), ("/rest/items/Test_Item", "/rest/sitemaps/parity", "/basicui/app?sitemap=parity")
    for _ in range(200):
        missing = [path for path in wanted if _call(base + path)[0] != 200]
        if not missing:
            break
        time.sleep(3)
    else:
        raise EnvError(f"openHAB did not offer {', '.join(missing)} within 10 minutes")
    for _ in range(20):
        _call(base + "/rest/items/Test_Item/state", "0")
        time.sleep(1)
        if json.loads(_call(base + "/rest/items/Test_Item")[1] or "{}").get("state") == "0":
            ctx.log("  the sitemap Parity is there and its slider Test Item is at 0")
            return "unused-" + secrets.token_hex(8)
    raise EnvError("openHAB did not take the state 0 for Test_Item")


SITES["openhab-3530"] = DockerSite(
    name="openhab-3530", ready_path="/rest/", first_start_s=600, make_account=make_account,
    sign_in="the local server address http://10.0.2.2:12120; no user name and no password",
)
