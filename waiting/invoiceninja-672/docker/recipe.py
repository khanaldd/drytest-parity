"""Account recipe for the invoiceninja-672 server (Invoice Ninja 5.11.79).

As for invoiceninja-234, which was checked by hand on 2026-12-10: the image makes the first account and its company by itself, from
IN_USER_EMAIL (tester@example.com) and IN_PASSWORD (the generated password). POST /api/v1/login with them (and the header
X-Requested-With: XMLHttpRequest) gives the company token, which the API takes as "X-API-TOKEN".
A fresh server has no client, task, quote or invoice. Everything the task needs is made by the agents."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

EMAIL = "tester@example.com"  # the same as IN_USER_EMAIL in compose.yml
_AJAX = {"X-Requested-With": "XMLHttpRequest"}


def make_account(ctx: SiteContext) -> str:
    """Sign the account the image made in and return its company token (the API key)."""
    base, deadline = ctx.base_url.rstrip("/"), time.monotonic() + 180
    while True:  # the web server answers before the application behind it has finished its first start
        try:
            status, reply = ctx.http("POST", base + "/api/v1/login", dict(_AJAX), {"email": EMAIL, "password": ctx.password})
        except EnvError as error:  # a first request that takes longer than the call's time limit
            status, reply = 0, str(error)
        if status == 200 and isinstance(reply, dict):
            break
        if status in (401, 403, 422) or time.monotonic() > deadline:
            raise EnvError(f"Invoice Ninja did not sign '{EMAIL}' in (HTTP {status}: {str(reply)[:200]}); a server whose "
                           f"account has another password: ./servers.sh reset {ctx.name} starts it from nothing")
        time.sleep(5)
    try:
        token = reply["data"][0]["token"]["token"]
    except (KeyError, IndexError, TypeError):
        raise EnvError(f"Invoice Ninja's login answer has no company token: {str(reply)[:200]}") from None
    status, stored = ctx.http("GET", base + "/api/v1/clients", {**_AJAX, "X-API-TOKEN": token})
    if status != 200 or not isinstance(stored, dict):
        raise EnvError(f"Invoice Ninja did not answer /api/v1/clients with the new token (HTTP {status}: {str(stored)[:200]})")
    if stored.get("data"):
        raise EnvError(f"Invoice Ninja is not empty: ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  signed '{EMAIL}' in and took its API token")
    return token


SITES["invoiceninja-672"] = DockerSite(
    name="invoiceninja-672", ready_path="/", first_start_s=300, make_account=make_account,
    sign_in="Enter the server address 'http://10.0.2.2:14140', then sign in with the email 'tester@example.com' and the password.",
)
