"""Account recipe for the etar-2019 server (Nextcloud 32.0.3 with the Calendar app 6.1.3, CalDAV).

The image installs Nextcloud itself from NEXTCLOUD_ADMIN_USER / NEXTCLOUD_ADMIN_PASSWORD (MariaDB), so the account
'tester' exists once the server answers. The recipe installs the Calendar app at the pinned version by unpacking its
release archive into custom_apps, enables it, switches off the first-sign-in welcome window, and makes the user's
calendar 'Personal' (/calendars/tester/personal/) with CalDAV MKCALENDAR if Nextcloud has not made it yet. The 'token'
is the HTTP Basic value base64(user:password); the probes go to the adapter (adapter.py), which holds the account."""

import base64
import urllib.error
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

CALENDAR_VERSION = "6.1.3"
_URL = (f"https://github.com/nextcloud-releases/calendar/releases/download/v{CALENDAR_VERSION}/"
        f"calendar-v{CALENDAR_VERSION}.tar.gz")


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _shell(ctx: SiteContext, script: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", script)


def _personal(ctx: SiteContext) -> None:
    body = ('<?xml version="1.0" encoding="utf-8"?><c:mkcalendar xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
            "<d:set><d:prop><d:displayname>Personal</d:displayname><c:supported-calendar-component-set>"
            '<c:comp name="VEVENT"/></c:supported-calendar-component-set></d:prop></d:set></c:mkcalendar>').encode()
    auth = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    request = urllib.request.Request(f"{ctx.base_url}/remote.php/dav/calendars/{ctx.username}/personal/", data=body,
                                     method="MKCALENDAR",
                                     headers={"Authorization": f"Basic {auth}", "Content-Type": "application/xml"})
    try:
        with urllib.request.urlopen(request, timeout=60):  # noqa: S310 - the site's own server
            pass
    except urllib.error.HTTPError as exc:
        if exc.code != 405:  # 405: Nextcloud made it already (at the first sign-in)
            raise EnvError(f"MKCALENDAR personal failed (HTTP {exc.code})") from exc


def _account(ctx: SiteContext) -> str:
    if f"calendar: {CALENDAR_VERSION}" not in _occ(ctx, "app:list"):
        _shell(ctx, f"cd /tmp && curl -fsSL -o calendar.tgz {_URL} && tar -xzf calendar.tgz -C /var/www/html/custom_apps"
                    " && rm calendar.tgz")
        _occ(ctx, "app:enable", "calendar")
        if f"calendar: {CALENDAR_VERSION}" not in _occ(ctx, "app:list"):
            raise EnvError(f"the Calendar app {CALENDAR_VERSION} could not be installed")
    _shell(ctx, "php /var/www/html/occ app:disable firstrunwizard || true")
    _personal(ctx)
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["etar-2019"] = DockerSite(
    name="etar-2019", ready_path="/login", first_start_s=900, make_account=_account,
    sign_in="none in Etar itself; the sync adapter DAVx5 holds the CalDAV account (http://10.0.2.2:9239)",
    notes="DAVx5 4.5.9-ose must be installed beside Etar with the test account added and 'Personal' synced before "
          "every app run (a reset server has a new password)",
)
