"""Account recipe for the beecount-574 server (BeeCount Cloud 1.8.0).

The image makes the account from BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD (compose.yml) and prints no password then. The key
for the probes is the one a sign-in on the website gives. There is no ledger and no asset account."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

EMAIL = "tester@example.test"  # the same as in compose.yml


def _account(ctx: SiteContext) -> str:
    api, deadline = ctx.base_url.rstrip("/") + "/api/v1", time.monotonic() + 60
    while True:
        status, answer = ctx.http("POST", api + "/auth/login", {}, {"email": EMAIL, "password": ctx.password, "client_type": "web"})
        if status == 200 and isinstance(answer, dict) and answer.get("access_token"):
            break
        if time.monotonic() > deadline:
            raise EnvError(f"BeeCount Cloud did not sign '{EMAIL}' in (HTTP {status})")
        time.sleep(1)
    token = str(answer["access_token"])
    status, accounts = ctx.http("GET", api + "/read/workspace/accounts", {"Authorization": f"Bearer {token}"})
    if status != 200 or accounts:
        raise EnvError(f"BeeCount Cloud does not start without asset accounts (HTTP {status}): {str(accounts)[:200]}")
    ctx.log("  signed in; no asset account is stored")
    return token


SITES["beecount-574"] = DockerSite(
    name="beecount-574", ready_path="/healthz", first_start_s=300, make_account=_account,
    sign_in="Cloud service BeeCount Cloud with the server's address, the e-mail address and the password",
)
