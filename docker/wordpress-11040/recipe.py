"""Account recipe for the wordpress-11040 server (WordPress 5.3.2).

setup.php, run in the WordPress container, installs the site with the account 'tester' and one published post, and makes a key.
The 'token' is that key: the tool sends it as X-Parity-Key to read the content list (probe.php)."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _account(ctx: SiteContext) -> str:
    lines = [line.strip() for line in ctx.compose("exec", "-T", "-u", "www-data", "wordpress", "php", "/parity/setup.php").splitlines()]
    key = next((line for line in reversed(lines) if line), "")
    if len(key) != 40 or not key.isalnum():
        raise EnvError("WordPress's set-up gave no key for the probes")
    deadline = time.monotonic() + 30
    while True:
        status, found = ctx.http("GET", ctx.base_url.rstrip("/") + "/wp-json/parity/v1/content", {"X-Parity-Key": key})
        if status == 200 and len(found) == 1:
            break
        if time.monotonic() > deadline:
            raise EnvError(f"the content list is not as set up (HTTP {status}): {str(found)[:200]}")
        time.sleep(1)
    ctx.log("  the site has the account tester and one published post")
    return key


SITES["wordpress-11040"] = DockerSite(
    name="wordpress-11040", ready_path="/wp-login.php", first_start_s=600, make_account=_account,
    sign_in="Log in > Log in by entering your site address, then the user name and the password",
)
