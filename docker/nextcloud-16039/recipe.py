"""Account recipe for the nextcloud-16039 server (Nextcloud 32.0.2).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the starting data of the crawl repository's proof
(harness/prove_nextcloud16039.py): the file Projects/2026/Clients/harbour-brief.pdf with a link share named 'Harbour client copy',
a download limit of 5, and two downloads through the link.
The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

FILE = "/Projects/2026/Clients/harbour-brief.pdf"
LABEL = "Harbour client copy"


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _shell(ctx: SiteContext, script: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "sh", "-c", script)


def _account(ctx: SiteContext) -> str:
    # Nextcloud's welcome window opens over the page at an account's first sign-in: onboarding, not part of the task.
    _shell(ctx, "php /var/www/html/occ app:disable firstrunwizard || true")
    enabled = _occ(ctx, "app:list").partition("Disabled:")[0]
    if " - files_downloadlimit:" not in enabled:
        raise EnvError("download limits are not on in this Nextcloud")
    basic = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    headers = {"Authorization": f"Basic {basic}", "OCS-APIRequest": "true", "Accept": "application/json"}

    def ask(method: str, path: str, body: dict[str, object] | None = None) -> object:
        status, answer = ctx.http(method, ctx.base_url.rstrip("/") + path, headers, body)
        if status != 200 or not isinstance(answer, dict):
            raise EnvError(f"Nextcloud answered {method} {path.split('/api/')[0]} with HTTP {status}: {str(answer)[:200]}")
        return answer["ocs"]["data"]

    shares = "/ocs/v2.php/apps/files_sharing/api/v1/shares"
    if not ask("GET", shares):
        home = f"/var/www/html/data/{ctx.username}/files"
        _shell(ctx, f"mkdir -p {home}/Projects/2026/Clients && cp /seed/harbour-brief.pdf {home}{FILE}")
        _occ(ctx, "files:scan", ctx.username)
        link = ask("POST", shares, {"path": FILE, "shareType": 3, "label": LABEL})["token"]
        limit = f"/ocs/v2.php/apps/files_downloadlimit/api/v1/{link}/limit"
        ask("PUT", limit, {"limit": 5})
        for _ in range(4):  # one download can count twice (its first answer only leads on to the file)
            if ask("GET", limit)["count"] >= 2:
                break
            _shell(ctx, f"curl -fsSL -o /dev/null http://localhost/s/{link}/download")
        if (state := ask("GET", limit)) != {**state, "limit": 5, "count": 2}:
            raise EnvError(f"the link does not stand at 2 of 5 downloads: {state}")
    ctx.log(f"  {FILE[1:]} has the link '{LABEL}', downloaded 2 of 5 times")
    return basic


SITES["nextcloud-16039"] = DockerSite(
    name="nextcloud-16039", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the server address, then the account name and the password on the server's own page",
)
