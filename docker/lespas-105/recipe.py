"""Account recipe for the lespas-105 server (Nextcloud 25.0.2).

The image installs Nextcloud itself with the account 'tester'. The recipe removes Nextcloud's sample files, which hold pictures
of their own, and checks that the account has no picture yet. Returns base64(user:password), which the tool sends as the
Authorization header.
"""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _account(ctx: SiteContext) -> str:
    # The image has copied the sample files into the account while it installed Nextcloud.
    # The folder Photos stays, as in every new account: the website puts uploaded pictures there, and each upload failed without it.
    ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c",
                f"rm -rf /var/www/html/data/{ctx.username}/files/* && mkdir /var/www/html/data/{ctx.username}/files/Photos")
    _occ(ctx, "files:scan", ctx.username)
    # Nextcloud's welcome window opens over the page at an account's first sign-in: onboarding, not part of the task.
    _occ(ctx, "app:disable", "firstrunwizard")
    status, stored = ctx.http("GET", ctx.base_url.replace(":12405", ":13405") + "/pictures", {})
    if status != 200 or stored:
        raise EnvError(f"the account's list of pictures is not empty (HTTP {status}): {str(stored)[:200]}")
    ctx.log("  the account has no picture yet")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["lespas-105"] = DockerSite(
    name="lespas-105", ready_path="/login", first_start_s=420, make_account=_account,
    sign_in="the server address, then the account name and the password on the server's own page",
)
