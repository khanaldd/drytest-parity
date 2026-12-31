"""Account recipe for the kashcal-363 server (Nextcloud 32.0.10 with the Calendar app).

The image installs Nextcloud itself from NEXTCLOUD_ADMIN_USER / NEXTCLOUD_ADMIN_PASSWORD (MariaDB, because
MYSQL_HOST is set), so the account 'tester' exists once the server answers. The recipe enables the
Calendar app if it is not already enabled (occ app:enable calendar), and returns the HTTP Basic
value base64(user:password) as the token: the adapter (docker/kashcal-363/adapter.py) and the tool's API calls
send it as the Authorization header.

The run's calendars are NOT made here: [[prepare]] in config/kashcal-363/service.toml makes them through the
adapter, and [[cleanup]] removes them.
"""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _account(ctx: SiteContext) -> str:
    if " - calendar:" not in _occ(ctx, "app:list"):
        _occ(ctx, "app:enable", "calendar")
        if " - calendar:" not in _occ(ctx, "app:list"):
            raise EnvError("the Calendar app could not be enabled")
    # Nextcloud's welcome window opens over the page at an account's first sign-in: onboarding, not part of the task.
    _occ(ctx, "app:disable", "firstrunwizard")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["kashcal-363"] = DockerSite(
    name="kashcal-363", ready_path="/login", first_start_s=420, make_account=_account,
    sign_in="a CalDAV account: the Nextcloud address, the account name and the password",
)
