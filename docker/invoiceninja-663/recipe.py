"""Account recipe for the invoiceninja-663 server (Invoice Ninja 5.10.4).

The image makes the first account and its company by itself, from IN_USER_EMAIL (tester@example.com) and IN_PASSWORD, which the compose
file sets. POST /api/v1/login answers with the company's token, which the API takes as X-API-TOKEN (as for invninja-719). A fresh server
has no expense: the agents make the one that the report is about. The payment type 'Cash' is one of Invoice Ninja's own."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

EMAIL = "tester@example.com"  # the same as IN_USER_EMAIL in compose.yml
_AJAX = {"X-Requested-With": "XMLHttpRequest"}


def make_account(ctx: SiteContext) -> str:
    """Sign the account the image made in and return its company token (the API key)."""
    base, deadline = ctx.base_url.rstrip("/") + "/api/v1", time.monotonic() + 300
    while True:  # the web server answers before the application behind it has finished its first start
        try:
            status, reply = ctx.http("POST", base + "/login", dict(_AJAX), {"email": EMAIL, "password": ctx.password})
        except EnvError as error:  # a first request that takes longer than the call's time limit
            status, reply = 0, str(error)
        if status == 200 and isinstance(reply, dict):
            break
        if time.monotonic() > deadline:  # also after a refusal: the account is the last thing that the first start makes
            raise EnvError(f"Invoice Ninja did not sign '{EMAIL}' in (HTTP {status}: {str(reply)[:200]}); a server whose "
                           f"account has another password: ./servers.sh reset {ctx.name} starts it from nothing")
        time.sleep(15 if status == 429 else 5)
    try:
        token = str(reply["data"][0]["token"]["token"])
    except (KeyError, IndexError, TypeError):
        raise EnvError("Invoice Ninja's login answer has no company token") from None
    status, found = ctx.http("GET", base + "/expenses?per_page=100", {**_AJAX, "X-API-TOKEN": token})
    if status != 200 or not isinstance(found, dict) or not isinstance(found.get("data"), list):
        raise EnvError(f"Invoice Ninja did not list its expenses with the new token (HTTP {status}: {str(found)[:200]})")
    if found["data"]:
        raise EnvError(f"Invoice Ninja already has {len(found['data'])} expenses: ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  signed '{EMAIL}' in and took its API token; no expense is stored")
    return token


SITES["invoiceninja-663"] = DockerSite(
    name="invoiceninja-663", ready_path="/", first_start_s=420, make_account=make_account,
    sign_in="Self-hosted, the server address http://10.0.2.2:17420, the email 'tester@example.com' and the password",
)
