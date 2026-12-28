"""Account recipe for the contacts-182 server (Nextcloud 31.0.6 with the Contacts app 7.1.4).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Contacts app. The address book Contacts, which Nextcloud
makes for every account, stays empty. The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

CONTACTS_VERSION = "7.1.4"
CONTACTS_URL = f"https://github.com/nextcloud-releases/contacts/releases/download/v{CONTACTS_VERSION}/contacts-v{CONTACTS_VERSION}.tar.gz"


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
    _install(ctx, "contacts", CONTACTS_VERSION, CONTACTS_URL)
    # curl inside the container signs in with the password the container was started with; no command here names it.
    dav = 'curl -sS -u "$NEXTCLOUD_ADMIN_USER:$NEXTCLOUD_ADMIN_PASSWORD"'
    books = _shell(ctx, f"{dav} -X PROPFIND -H 'Depth: 1' http://localhost/remote.php/dav/addressbooks/users/{ctx.username}/")
    if "/contacts/" not in books:
        raise EnvError(f"Nextcloud has no address book for {ctx.username}: {books[:200]}")
    held = _shell(ctx, f"{dav} -X PROPFIND -H 'Depth: 1' http://localhost/remote.php/dav/addressbooks/users/{ctx.username}/contacts/")
    if ".vcf" in held:
        raise EnvError(f"the address book is not empty: ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log("  the empty address book Contacts is there")
    return base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()


SITES["contacts-182"] = DockerSite(
    name="contacts-182", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the Nextcloud address, the account name and the password in DAVx5",
)
