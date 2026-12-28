"""Account recipe for the invoiceninja-234 server (Invoice Ninja 5.14.1).

Checked by hand on 2026-12-10 against a fresh server (see compose.yml for what the server needed to start):

- The image makes the first account and its company by itself, from IN_USER_EMAIL (tester@example.com) and IN_PASSWORD
  (the generated password), which the compose file sets. The app and the website sign in with the email address.
- POST /api/v1/login {email, password} (with the header X-Requested-With: XMLHttpRequest) answers
  {"data": [{"token": {"token": "<64 characters>", ...}, ...}]}. That company token is the API key: the API takes it as
  "X-API-TOKEN: <token>".
- A fresh server has no client, product or invoice. A server that has an invoice is refused: the probe lists them all.

The client, the product and the invoice are made in the task, by the agents.
"""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

EMAIL = "tester@example.com"  # the same as IN_USER_EMAIL in compose.yml
_AJAX = {"X-Requested-With": "XMLHttpRequest"}


def make_account(ctx: SiteContext) -> str:
    """Sign the account the image made in and return its company token (the API key)."""
    deadline = time.monotonic() + 180
    while True:  # the web server answers before the application behind it has finished its first start
        try:
            status, reply = ctx.http("POST", ctx.base_url.rstrip("/") + "/api/v1/login", dict(_AJAX),
                                     {"email": EMAIL, "password": ctx.password})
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
    status, invoices = ctx.http("GET", ctx.base_url.rstrip("/") + "/api/v1/invoices", {**_AJAX, "X-API-TOKEN": token})
    if status != 200 or not isinstance(invoices, dict):
        raise EnvError(f"Invoice Ninja did not list its invoices with the new token (HTTP {status}: {invoices})")
    count = (invoices.get("meta") or {}).get("pagination", {}).get("total", len(invoices.get("data", [])))
    if count:
        raise EnvError(f"Invoice Ninja already has {count} invoices: ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  signed '{EMAIL}' in and took its API token")
    return token


SITES["invoiceninja-234"] = DockerSite(
    name="invoiceninja-234",
    ready_path="/",
    first_start_s=240,
    make_account=make_account,
    sign_in="Enter the server address 'http://10.0.2.2:9300', then sign in with the email 'tester@example.com' and the password.",
)
