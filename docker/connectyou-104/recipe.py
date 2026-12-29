"""Account recipe for the connectyou-104 server (Nextcloud 26.0.2 with the Contacts app 5.3.2).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Contacts app at a fixed version.
The report's situation is made here: one contact, Nora Field, in
the address book Contacts. Connect You lists only accounts that hold a contact: without one it offers no account to choose, as in the
dataset repository's proof.
The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

VERSION = "5.3.2"
URL = f"https://github.com/nextcloud-releases/contacts/releases/download/v{VERSION}/contacts-v{VERSION}.tar.gz"
CARD = "BEGIN:VCARD|VERSION:3.0|UID:parity-nora-field|N:Field;Nora;;;|FN:Nora Field|TEL;TYPE=CELL:5550160|EMAIL:nora.field@example.com|END:VCARD|"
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
    _install(ctx, "contacts")
    lines = CARD.replace("|", "\\r\\n")
    code = _shell(ctx, f"printf '{lines}' | {DAV} -X PUT -H 'Content-Type: text/vcard; charset=utf-8' --data-binary @- "
                       f"http://localhost/remote.php/dav/addressbooks/users/{ctx.username}/contacts/parity-nora-field.vcf").strip()
    if code not in ("201", "204"):
        raise EnvError(f"the contact Nora Field could not be made (HTTP {code})")
    ctx.log("  the address book Contacts with the contact Nora Field is there")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["connectyou-104"] = DockerSite(
    name="connectyou-104", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the Nextcloud address, the account name and the password in DAVx5",
)
