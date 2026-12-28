"""Account recipe for the nccookbook-118 server (Nextcloud 23.0.3 with the Cookbook server app 0.9.10).

The image installs Nextcloud itself from NEXTCLOUD_ADMIN_USER / NEXTCLOUD_ADMIN_PASSWORD (MariaDB), so the account
'tester' exists once the server answers. The recipe installs the Cookbook app at the pinned version by unpacking its
release archive into custom_apps, enables it, and switches off the first-sign-in welcome window. The 'token' is the
HTTP Basic value base64(user:password): Cookbook's API takes the account as Basic credentials."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

COOKBOOK_VERSION = "0.9.10"
_URL = f"https://github.com/nextcloud/cookbook/releases/download/v{COOKBOOK_VERSION}/Cookbook-{COOKBOOK_VERSION}.tar.gz"


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _shell(ctx: SiteContext, script: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", script)


def _account(ctx: SiteContext) -> str:
    if f"cookbook: {COOKBOOK_VERSION}" not in _occ(ctx, "app:list"):
        _shell(ctx, f"cd /tmp && curl -fsSL -o cookbook.tgz {_URL} && tar -xzf cookbook.tgz -C /var/www/html/custom_apps"
                    " && rm cookbook.tgz")
        _occ(ctx, "app:enable", "cookbook")
        if f"cookbook: {COOKBOOK_VERSION}" not in _occ(ctx, "app:list"):
            raise EnvError(f"the Cookbook app {COOKBOOK_VERSION} could not be installed")
    _shell(ctx, "php /var/www/html/occ app:disable firstrunwizard || true")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["nccookbook-118"] = DockerSite(
    name="nccookbook-118", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the server address http://10.0.2.2:9234, the user name and the password",
)
