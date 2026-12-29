"""Account recipe for the k9-954 server: the mailbox tester@example.test with one draft in it.

The report starts from a draft that another mail program wrote; the app cannot make such a draft, so the recipe puts it there, as the crawl
repository's proof did (harness/prove_k9954.py). Dovecot takes the account with the password of its environment and makes the folders at the first sign-in. The probes go to desk.py; the
'token' is only the password's stand-in for the tool, which asks for one."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def make_account(ctx: SiteContext) -> str:
    deadline = time.monotonic() + 60
    while True:
        status, answer = ctx.http("POST", "http://127.0.0.1:16810/welcome", {}, {})
        if status == 200 and answer.get("drafts") == 1:
            break
        if time.monotonic() > deadline:
            raise EnvError(f"the mailbox is not as set up (HTTP {status}): {str(answer)[:300]}")
        time.sleep(1)
    status, held = ctx.http("GET", "http://127.0.0.1:16810/drafts", {})
    if status != 200 or len(held) != 1 or held[0]["attachments"] != 1 or held[0]["size"] <= 131072:
        raise EnvError(f"the draft is not as set up (HTTP {status}): {str(held)[:300]}")
    ctx.log(f"  the mailbox {ctx.username} has one draft with an attachment ({held[0]['size']} bytes); its other folders are empty")
    return "none"


SITES["k9-954"] = DockerSite(
    name="k9-954", ready_path="/", first_start_s=300, make_account=make_account,
    sign_in="manual setup: IMAP 10.0.2.2:16313 and SMTP 10.0.2.2:16315, no encryption, 'tester@example.test' and the password",
)
