"""Account recipe for the readyou-398 server (FreshRSS 1.21.0): the Fever API and one feed with seven unread articles.

The image makes the user 'tester' with the API password from its environment. setup.php, run in the container, subscribes that user to
the feed of desk.py and files each article under the day it came out. The probes go to desk.py; the 'token' is only the password's
stand-in for the tool, which asks for one."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ARTICLES = 7


def make_account(ctx: SiteContext) -> str:
    said = [line.strip() for line in ctx.compose("exec", "-T", "-u", "www-data", "freshrss", "php", "/parity/setup.php").splitlines()]
    if next((line for line in reversed(said) if line), "") != str(ARTICLES):
        raise EnvError(f"FreshRSS did not take the feed: {' '.join(said)[-300:]}")
    deadline = time.monotonic() + 30
    while True:
        status, listed = ctx.http("GET", "http://127.0.0.1:13850/entries", {})
        if status == 200 and len(listed) == ARTICLES and all(item["status"] == "unread" for item in listed):
            break
        if time.monotonic() > deadline:
            raise EnvError(f"the articles are not as set up (HTTP {status}): {str(listed)[:300]}")
        time.sleep(1)
    ctx.log(f"  the account '{ctx.username}' has the feed Harbour News with {ARTICLES} unread articles; the Fever API is on")
    return "none"


SITES["readyou-398"] = DockerSite(
    name="readyou-398", ready_path="/i/", first_start_s=300, make_account=make_account,
    sign_in="Settings > Accounts > Add accounts > Fever: the address http://10.0.2.2:12850/api/fever.php, 'tester' and the password",
)
