"""Account recipe for the moneybuster-75 server (Nextcloud 22.1.1 with the Cospend app 1.3.7).

The image installs Nextcloud itself from NEXTCLOUD_ADMIN_USER / NEXTCLOUD_ADMIN_PASSWORD (MariaDB, because
MYSQL_HOST is set), so the account 'tester' exists once the server answers. The recipe installs the Cospend
server app at the exact version from the report (occ app:install would take the newest one) by unpacking its
release archive into custom_apps, and enables it, and switches off the first-sign-in welcome window. The 'token' is the HTTP Basic value base64(user:password):
Cospend's /api-priv/ routes take the Nextcloud account as Basic credentials."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

COSPEND_VERSION = "1.3.7"
_URL = f"https://github.com/julien-nc/cospend-nc/releases/download/v{COSPEND_VERSION}/cospend-{COSPEND_VERSION}.tar.gz"


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _shell(ctx: SiteContext, script: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", script)


def _account(ctx: SiteContext) -> str:
    if f"cospend: {COSPEND_VERSION}" not in _occ(ctx, "app:list"):
        _shell(ctx, f"cd /tmp && curl -fsSL -o cospend.tgz {_URL} && tar -xzf cospend.tgz -C /var/www/html/custom_apps && rm cospend.tgz")
        _occ(ctx, "app:enable", "cospend")
        if f"cospend: {COSPEND_VERSION}" not in _occ(ctx, "app:list"):
            raise EnvError(f"the Cospend app {COSPEND_VERSION} could not be installed")
    # Nextcloud's welcome window ("Nextcloud Hub") opens over the page at an account's first sign-in. Every blank run
    # starts on a reset server, so every website run met it and could not reach Cospend (2026-12-07). It is part of
    # the server's onboarding, not of the task, so it is switched off.
    _shell(ctx, "php /var/www/html/occ app:disable firstrunwizard || true")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["moneybuster-75"] = DockerSite(
    name="moneybuster-75", ready_path="/login", first_start_s=420, make_account=_account,
    sign_in="the Nextcloud address and the account name and password, or the project id of the Cospend project",
)
