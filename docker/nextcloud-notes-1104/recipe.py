"""Account recipe for the nextcloud-notes-1104 server (Nextcloud 17.0.10 with the Notes app 3.6.4).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Notes app at the reporter's version and looks that no
note is there: writing the note is the task.
The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

NOTES_VERSION = "3.6.4"
NOTES_URL = f"https://github.com/nextcloud/notes/releases/download/v{NOTES_VERSION}/notes.tar.gz"


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _shell(ctx: SiteContext, script: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", script)


def _install(ctx: SiteContext, app: str, version: str, url: str) -> None:
    """The add-on at exactly this version: Nextcloud's own store always gives the newest."""
    if f"{app}: {version}" not in _occ(ctx, "app:list"):
        _shell(ctx, f"mkdir -p /var/www/html/custom_apps && cd /tmp && curl -fsSL --retry 3 -o {app}.tgz {url}"
                    f" && tar -xzf {app}.tgz -C /var/www/html/custom_apps && rm {app}.tgz")
        told = _shell(ctx, f"php /var/www/html/occ app:enable {app} 2>&1 || true")  # what counts is the list below
        if f"{app}: {version}" not in _occ(ctx, "app:list").partition("Disabled:")[0]:
            raise EnvError(f"the {app} app {version} could not be installed: {told[-300:]}")
    _shell(ctx, "php /var/www/html/occ app:disable firstrunwizard || true")


def _account(ctx: SiteContext) -> str:
    _install(ctx, "notes", NOTES_VERSION, NOTES_URL)
    basic = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    headers = {"Authorization": f"Basic {basic}", "OCS-APIRequest": "true", "Accept": "application/json"}
    status, notes = ctx.http("GET", ctx.base_url.rstrip("/") + "/index.php/apps/notes/api/v1/notes", headers)
    if status != 200 or notes != []:
        raise EnvError(f"Notes does not start without notes (HTTP {status}: {str(notes)[:200]})")
    ctx.log(f"  the Notes app {NOTES_VERSION} is there, without a note")
    return basic


SITES["nextcloud-notes-1104"] = DockerSite(
    name="nextcloud-notes-1104", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the Nextcloud address, the account name and the password in the Nextcloud app",
)
