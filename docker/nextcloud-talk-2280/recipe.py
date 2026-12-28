"""Account recipe for the nextcloud-talk-2280 server (Nextcloud 24.0.12 with the Talk app 14.0.3).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Talk app at the version the report names and the
starting data of the crawl repository's proof (harness/prove_nextcloudtalk2280.py): an empty group conversation, and the folder
Talk, without which Talk's server refuses the app's first share (the website makes it by itself).
The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

TALK_VERSION = "14.0.3"
TALK_URL = f"https://github.com/nextcloud-releases/spreed/releases/download/v{TALK_VERSION}/spreed-v{TALK_VERSION}.tar.gz"
ROOM = "Timetable"


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _shell(ctx: SiteContext, script: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", script)


def _account(ctx: SiteContext) -> str:
    if f"spreed: {TALK_VERSION}" not in _occ(ctx, "app:list"):
        _shell(ctx, f"mkdir -p /var/www/html/custom_apps && cd /tmp && curl -fsSL --retry 3 -o talk.tgz {TALK_URL}"
                    " && tar -xzf talk.tgz -C /var/www/html/custom_apps && rm talk.tgz")
        _occ(ctx, "app:enable", "spreed")
        if f"spreed: {TALK_VERSION}" not in _occ(ctx, "app:list"):
            raise EnvError(f"the Talk app {TALK_VERSION} could not be installed")
    _shell(ctx, "php /var/www/html/occ app:disable firstrunwizard || true")
    basic = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    headers = {"Authorization": f"Basic {basic}", "OCS-APIRequest": "true", "Accept": "application/json"}
    rooms = ctx.base_url.rstrip("/") + "/ocs/v2.php/apps/spreed/api/v4/room"
    status, answer = ctx.http("GET", rooms, headers)
    if status != 200:
        raise EnvError(f"Talk did not list its conversations (HTTP {status})")
    if not any(room["displayName"] == ROOM for room in answer["ocs"]["data"]):
        status, answer = ctx.http("POST", rooms, headers, {"roomType": 2, "roomName": ROOM})
        if status != 201:
            raise EnvError(f"the conversation could not be made (HTTP {status}): {str(answer)[:200]}")
        _shell(ctx, "mkdir -p /var/www/html/data/tester/files/Talk")
        _occ(ctx, "files:scan", "tester")
    ctx.log(f"  the conversation '{ROOM}' is there, empty")
    return basic


SITES["nextcloud-talk-2280"] = DockerSite(
    name="nextcloud-talk-2280", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the Nextcloud address, then the account name and the password on the server's own page",
)
