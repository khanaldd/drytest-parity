"""Account recipe for the avocook-129 server (Nextcloud 31.0.4 with the Cookbook app 0.11.12).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Cookbook app at a fixed version: 0.11.12, the
newest one for Nextcloud 31 when the report was written (the dataset repository's proof took the one from Nextcloud's store and
does not name it). There is no recipe yet: the report begins with a new one. Returns base64(user:password): Cookbook's API takes the
account as Basic credentials."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

VERSION = "0.11.12"
URL = f"https://github.com/nextcloud/cookbook/releases/download/v{VERSION}/cookbook.tar.gz"


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _shell(ctx: SiteContext, script: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", script)


def _account(ctx: SiteContext) -> str:
    if f"cookbook: {VERSION}" not in _occ(ctx, "app:list"):
        _shell(ctx, f"mkdir -p /var/www/html/custom_apps && cd /tmp && curl -fsSL --retry 3 -o cookbook.tgz {URL}"
                    " && tar -xzf cookbook.tgz -C /var/www/html/custom_apps && rm cookbook.tgz")
        _occ(ctx, "app:enable", "cookbook")
        if f"cookbook: {VERSION}" not in _occ(ctx, "app:list"):
            raise EnvError(f"the Cookbook app {VERSION} could not be installed")
    # Nextcloud's welcome window opens over the page at an account's first sign-in: onboarding, not part of the task.
    _shell(ctx, "php /var/www/html/occ app:disable firstrunwizard || true")
    token = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    status, recipes = ctx.http("GET", ctx.base_url + "/index.php/apps/cookbook/api/v1/recipes",
                               {"Authorization": f"Basic {token}", "OCS-APIRequest": "true"})
    if status != 200 or recipes != []:
        raise EnvError(f"Cookbook does not start without recipes (HTTP {status}): {str(recipes)[:200]}")
    ctx.log(f"  the Cookbook app {VERSION} is there, without a recipe")
    return token


SITES["avocook-129"] = DockerSite(
    name="avocook-129", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="Connect Nextcloud account: the address http://10.0.2.2:17550, the user name and the password",
)
