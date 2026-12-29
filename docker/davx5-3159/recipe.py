"""Account recipe for the davx5-3159 server (Nextcloud 31.0.8 with the Calendar app 5.5.24).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Calendar app at a fixed version.
It makes the empty calendar Personal. The account's
time zone is the reporter's, America/Costa_Rica, so that the website makes events in it too.
The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

VERSION = "5.5.24"
URL = f"https://github.com/nextcloud-releases/calendar/releases/download/v{VERSION}/calendar-v{VERSION}.tar.gz"
LISTS = (("personal", "Personal", ""),)
# curl inside the container signs in with the password the container was started with; no command here names it.
DAV = 'curl -sS -o /dev/null -w "%{http_code}" -u "$NEXTCLOUD_ADMIN_USER:$NEXTCLOUD_ADMIN_PASSWORD"'


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _shell(ctx: SiteContext, script: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", script)


def _install(ctx: SiteContext, app: str) -> None:
    """The add-on at exactly this version: Nextcloud's own store always gives the newest."""
    if f"{app}: {VERSION}" not in _occ(ctx, "app:list"):
        _shell(ctx, f"mkdir -p /var/www/html/custom_apps && cd /tmp && curl -fsSL --retry 3 -o {app}.tgz {URL}"
                    f" && tar -xzf {app}.tgz -C /var/www/html/custom_apps && rm {app}.tgz")
        _occ(ctx, "app:enable", app)
        if f"{app}: {VERSION}" not in _occ(ctx, "app:list"):
            raise EnvError(f"the {app} app {VERSION} could not be installed")
    _shell(ctx, "php /var/www/html/occ app:disable firstrunwizard || true")


def _account(ctx: SiteContext) -> str:
    _install(ctx, "calendar")
    for address, name, colour in LISTS:
        shade = f"<a:calendar-color>{colour}</a:calendar-color>" if colour else ""
        body = ('<?xml version="1.0"?><c:mkcalendar xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/"><d:set><d:prop>'
                f'<d:displayname>{name}</d:displayname>{shade}<c:supported-calendar-component-set><c:comp name="VEVENT"/>'
                "</c:supported-calendar-component-set></d:prop></d:set></c:mkcalendar>")
        code = _shell(ctx, f"{DAV} -X MKCALENDAR -H 'Content-Type: application/xml' --data '{body}' "
                           f"http://localhost/remote.php/dav/calendars/{ctx.username}/{address}/").strip()
        if code not in ("201", "405"):  # 405: it is there already
            raise EnvError(f"the calendar {name} could not be made (HTTP {code})")
        ctx.log(f"  the empty calendar {name} is there")
    for app in ("core", "calendar"):
        _occ(ctx, "user:setting", ctx.username, app, "timezone", "America/Costa_Rica")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["davx5-3159"] = DockerSite(
    name="davx5-3159", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the Nextcloud address, the account name and the password in DAVx5",
)
