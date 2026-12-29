"""Account recipe for the nextcloud-deck-204 server (Nextcloud 17.0.10 with the Deck app 0.8.2).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Deck app, the newest version that takes Nextcloud 17, which
is what the crawl repository's proof got from Nextcloud's store, and its starting data (harness/prove_nextclouddeck204.py): a board
with two lists. The card, its due time and the move are the task.
The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

DECK_VERSION = "0.8.2"
DECK_URL = f"https://github.com/nextcloud/deck/releases/download/v{DECK_VERSION}/deck.tar.gz"
BOARD, LISTS = "Parity", ("To do", "Doing")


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
    _install(ctx, "deck", DECK_VERSION, DECK_URL)
    basic = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    api = ctx.base_url.rstrip("/") + "/index.php/apps/deck/api/v1.0"
    headers = {"Authorization": f"Basic {basic}", "OCS-APIRequest": "true", "Accept": "application/json"}

    def ask(method: str, path: str, body: dict[str, object] | None = None) -> dict[str, object]:
        status, answer = ctx.http(method, api + path, headers, body)
        if status != 200 or not isinstance(answer, dict):
            raise EnvError(f"Deck answered {method} {path} with HTTP {status}: {str(answer)[:200]}")
        return answer

    status, boards = ctx.http("GET", api + "/boards", headers)
    if status != 200 or not isinstance(boards, list):
        raise EnvError(f"Deck did not list its boards (HTTP {status})")
    if not any(board.get("title") == BOARD for board in boards):
        board = ask("POST", "/boards", {"title": BOARD, "color": "0082c9"})["id"]
        for order, title in enumerate(LISTS):
            ask("POST", f"/boards/{board}/stacks", {"title": title, "order": order})
    ctx.log(f"  the board {BOARD} is there, with the empty lists {' and '.join(LISTS)}")
    return basic


SITES["nextcloud-deck-204"] = DockerSite(
    name="nextcloud-deck-204", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the Nextcloud address, the account name and the password in the Nextcloud app",
)
