"""Account recipe for the nextcloud-talk-5420 server (Nextcloud 32.0.0 with the Talk app 22.0.2).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Talk app and, as in the crawl repository's proof
(harness/prove_nextcloudtalk5420.py), a second, made-up account to mention. Making a conversation with her is part of the task.
The 'token' is the HTTP Basic value base64(user:password)."""

import base64
import secrets

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

TALK_VERSION = "22.0.2"
TALK_URL = f"https://github.com/nextcloud-releases/spreed/releases/download/v{TALK_VERSION}/spreed-v{TALK_VERSION}.tar.gz"
MIRA, MIRA_NAME = "mira", "Mira Holm"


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
    _install(ctx, "spreed", TALK_VERSION, TALK_URL)
    basic = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    base = ctx.base_url.rstrip("/") + "/ocs/v2.php"
    headers = {"Authorization": f"Basic {basic}", "OCS-APIRequest": "true", "Accept": "application/json"}
    status, answer = ctx.first_answer(f"{base}/cloud/users", headers)
    if status != 200:
        raise EnvError(f"Nextcloud did not list its users (HTTP {status})")
    if MIRA not in answer["ocs"]["data"]["users"]:
        status, answer = ctx.http("POST", f"{base}/cloud/users", headers,
                                  {"userid": MIRA, "displayName": MIRA_NAME, "password": secrets.token_urlsafe(18) + "9a-Z"})
        if status != 200:
            raise EnvError(f"the account '{MIRA}' could not be made (HTTP {status}): {str(answer)[:200]}")
    status, answer = ctx.http("GET", f"{base}/apps/spreed/api/v4/room", headers)
    if status != 200:
        raise EnvError(f"Talk did not list its conversations (HTTP {status})")
    names = [room["displayName"] for room in answer["ocs"]["data"] if room.get("name") != MIRA]
    if len(names) != len(answer["ocs"]["data"]):
        raise EnvError(f"there is a conversation with {MIRA_NAME} already")
    ctx.log(f"  made the accounts '{ctx.username}' and '{MIRA}' ({MIRA_NAME}); they have no conversation with each other")
    ctx.log(f"  Talk's own conversations: {', '.join(names) or 'none'}")
    return basic


SITES["nextcloud-talk-5420"] = DockerSite(
    name="nextcloud-talk-5420", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the Nextcloud address, then the account name and the password on the server's own page",
)
