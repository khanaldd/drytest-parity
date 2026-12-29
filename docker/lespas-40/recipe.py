"""Account recipe for the lespas-40 server (Nextcloud 23.0.0).

The image installs Nextcloud itself with the account 'tester'. The recipe removes Nextcloud's sample files, which hold pictures
of their own, and checks that the account has no picture yet. Returns base64(user:password), which the tool sends as the
Authorization header. The albums and their pictures are made in the task."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _account(ctx: SiteContext) -> str:
    # The image has copied the sample files into the account while it installed Nextcloud.
    ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", f"rm -rf /var/www/html/data/{ctx.username}/files/*")
    _occ(ctx, "files:scan", ctx.username)
    # Nextcloud's welcome window opens over the page at an account's first sign-in: onboarding, not part of the task.
    _occ(ctx, "app:disable", "firstrunwizard")
    # The adapter remembers every picture it has seen, the sample ones too if it looked before they were removed: it starts anew.
    ctx.compose("restart", "adapter")
    adapter = ctx.base_url.replace(":17540", ":18040")
    ctx.wait_for(adapter + "/pictures")
    for view in ("/pictures", "/overwritten"):
        status, stored = ctx.http("GET", adapter + view, {})
        if status != 200 or stored:
            raise EnvError(f"the account does not start without pictures ({view}, HTTP {status}): {str(stored)[:200]}")
    ctx.log("  the account has no picture yet")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["lespas-40"] = DockerSite(
    name="lespas-40", ready_path="/login", first_start_s=420, make_account=_account,
    sign_in="the server 10.0.2.2:17540 with http in place of https, then the account name and the password on the server's own page",
)
