"""Account recipe for the tasks-1407 server (Nextcloud 31.0.9 with the Tasks app 0.18.1).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Tasks app at a fixed version (the crawl
repository's proof took the store's newest and did not note it) and the report's two lists, 'List 1' and 'List 2', both empty: the task and
its subtasks are made in the task. The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

TASKS_VERSION = "0.18.1"
TASKS_URL = f"https://github.com/nextcloud/tasks/releases/download/v{TASKS_VERSION}/tasks.tar.gz"


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _shell(ctx: SiteContext, script: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", script)


def _install(ctx: SiteContext, app: str, version: str, url: str) -> None:
    """The add-on at exactly this version: Nextcloud's own store always gives the newest."""
    if f"{app}: {version}" not in _occ(ctx, "app:list"):
        _shell(ctx, f"mkdir -p /var/www/html/custom_apps && cd /tmp && curl -fsSL --retry 3 -o {app}.tgz {url}"
                    f" && tar -xzf {app}.tgz -C /var/www/html/custom_apps && rm {app}.tgz")
        _occ(ctx, "app:enable", app)
        if f"{app}: {version}" not in _occ(ctx, "app:list"):
            raise EnvError(f"the {app} app {version} could not be installed")
    _shell(ctx, "php /var/www/html/occ app:disable firstrunwizard || true")


def _account(ctx: SiteContext) -> str:
    _install(ctx, "tasks", TASKS_VERSION, TASKS_URL)
    # curl inside the container signs in with the password the container was started with; no command here names it.
    dav = 'curl -sS -o /dev/null -w "%{http_code}" -u "$NEXTCLOUD_ADMIN_USER:$NEXTCLOUD_ADMIN_PASSWORD"'
    for place, name in (("list-1", "List 1"), ("list-2", "List 2")):
        body = (f'<?xml version="1.0"?><c:mkcalendar xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:set><d:prop><d:displayname>{name}'
                '</d:displayname><c:supported-calendar-component-set><c:comp name="VTODO"/></c:supported-calendar-component-set></d:prop></d:set></c:mkcalendar>')
        code = _shell(ctx, f"{dav} -X MKCALENDAR -H 'Content-Type: application/xml' --data '{body}' "
                           f"http://localhost/remote.php/dav/calendars/{ctx.username}/{place}/").strip()
        if code not in ("201", "405"):  # 405: the list is there already
            raise EnvError(f"the task list {name} could not be made (HTTP {code})")
    ctx.log("  the empty task lists List 1 and List 2 are there")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["tasks-1407"] = DockerSite(
    name="tasks-1407", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="a CalDAV account: http://10.0.2.2:16060/remote.php/dav/, the account name and the password",
)
