"""Account recipe for the meron-277 server: the empty mailboxes anna@example.test and bernd@example.test, with the same password.

Dovecot takes every account with the password of its environment and makes the folders at the first sign-in. The probes go to desk.py; the
'token' is only a stand-in for the tool, which asks for one."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def make_account(ctx: SiteContext) -> str:
    deadline = time.monotonic() + 60
    while True:
        status, answer = ctx.http("GET", "http://127.0.0.1:15310/health", {})
        if status == 200:
            break
        if time.monotonic() > deadline:
            raise EnvError(f"the mailboxes do not answer (HTTP {status}): {str(answer)[:300]}")
        time.sleep(1)
    status, held = ctx.http("GET", "http://127.0.0.1:15310/inboxes", {})
    if status != 200 or held:
        raise EnvError(f"the inboxes are not empty (HTTP {status}): {str(held)[:300]}")
    ctx.log("  the mailboxes anna@example.test and bernd@example.test are empty; both have the same password")
    return "none"


SITES["meron-277"] = DockerSite(
    name="meron-277", ready_path="/", first_start_s=300, make_account=make_account,
    sign_in="manual setup, twice: IMAP 10.0.2.2:14313 and SMTP 10.0.2.2:14315, no encryption, 'anna@example.test' and 'bernd@example.test' with the password",
)
