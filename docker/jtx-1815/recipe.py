"""Account recipe for the jtx-1815 server (Nextcloud 31.0.4 with the Tasks app 0.16.1).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Tasks app at the version of the crawl repository's
proof (harness/prove_jtx1815.py) and the proof's starting data: the task lists parity-src and parity-dst, and in parity-src one task
that was created on 2020-01-01. The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

TASKS_VERSION = "0.16.1"
TASKS_URL = f"https://github.com/nextcloud/tasks/releases/download/v{TASKS_VERSION}/tasks.tar.gz"
TASK = "\\r\\n".join([
    "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Parity//EN", "BEGIN:VTODO", "UID:parity1815", "DTSTAMP:20200101T000000Z",
    "CREATED:20200101T000000Z", "LAST-MODIFIED:20200101T000000Z", "SUMMARY:Parity seed task 1815", "DESCRIPTION:Seed description",
    "DUE:20270110T120000Z", "PRIORITY:5", "STATUS:NEEDS-ACTION", "END:VTODO", "END:VCALENDAR", ""])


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
    home = f"http://localhost/remote.php/dav/calendars/{ctx.username}"
    for name in ("parity-src", "parity-dst"):
        body = (f'<?xml version="1.0"?><c:mkcalendar xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:set><d:prop><d:displayname>{name}'
                '</d:displayname><c:supported-calendar-component-set><c:comp name="VTODO"/></c:supported-calendar-component-set></d:prop></d:set></c:mkcalendar>')
        code = _shell(ctx, f"{dav} -X MKCALENDAR -H 'Content-Type: application/xml' --data '{body}' {home}/{name}/").strip()
        if code not in ("201", "405"):  # 405: the list is there already
            raise EnvError(f"the task list {name} could not be made (HTTP {code})")
    code = _shell(ctx, f"printf '{TASK}' | {dav} -X PUT -H 'Content-Type: text/calendar' --data-binary @- {home}/parity-src/parity1815.ics").strip()
    if code not in ("201", "204"):
        raise EnvError(f"the task could not be stored (HTTP {code})")
    ctx.log("  the task lists parity-src and parity-dst are there, and one task from 2020-01-01 in parity-src")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["jtx-1815"] = DockerSite(
    name="jtx-1815", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the Nextcloud address, the account name and the password in DAVx5",
)
