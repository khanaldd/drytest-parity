"""Account recipe for the keepit-22 server (keepIT 1.0.0): the account, without a note.

As in the crawl repository's proof (harness/prove_keepit22.py) the account is registered over the API. keepIT takes a new password only
with a symbol in it, which the tool's passwords do not have: the account is registered with a password nobody needs, and then gets the
tool's one in the database (set_password.py, in the adapter's container; dhis2-58142 does the same). The probes go to the adapter, which
signs in by itself; the 'token' is only a stand-in for the tool, which asks for one."""

import secrets
import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER, EMAIL = "http://127.0.0.1:17960", "tester@example.com"  # the same address as KEEPIT_EMAIL in compose.yml


def make_account(ctx: SiteContext) -> str:
    api = ctx.base_url.rstrip("/") + "/api"
    ctx.wait_for(api + "/health", 180)
    first = {"email": EMAIL, "password": "First-" + secrets.token_hex(12) + "A1", "displayName": "Tester"}
    status, answer = ctx.http("POST", api + "/auth/register", {}, first)
    if status not in (200, 201):  # refused as well when an earlier try has made the account: the next steps tell
        ctx.log(f"  keepIT did not register '{EMAIL}' (HTTP {status}); it may be there already")
    ctx.run("adapter", "python", "/adapter/set_password.py")
    ctx.wait_for(ADAPTER + "/health", 60)
    deadline = time.monotonic() + 90
    while True:
        status, notes = ctx.http("GET", ADAPTER + "/notes", {})
        if status == 200 or time.monotonic() > deadline:
            break
        time.sleep(15)  # keepIT takes ten sign-ins a minute
    if status != 200 or notes != []:
        raise EnvError(f"keepIT does not start with the account and no note (HTTP {status}: {str(notes)[:200]}); "
                       f"./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  made the account '{EMAIL}'; no note is stored")
    return "unused-" + secrets.token_hex(8)


SITES["keepit-22"] = DockerSite(
    name="keepit-22", ready_path="/", first_start_s=300, make_account=make_account,
    sign_in="the server http://10.0.2.2:17460, the email 'tester@example.com' and the password",
)
