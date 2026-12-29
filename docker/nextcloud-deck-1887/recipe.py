"""Account recipe for the nextcloud-deck-1887 server (Nextcloud 34.0.1 with the Deck app 1.18.2).

The image installs Nextcloud itself with the account 'tester'. The recipe adds the Deck app at the version the report names and the
starting data of the crawl repository's proof (harness/prove_nextclouddeck1887.py): the board Parity with the list To do, the label
Parity and the card 'Parity colour card', which has the colour FF5733. The app cannot give a card a colour, only the website can.
The 'token' is the HTTP Basic value base64(user:password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

DECK_VERSION = "1.18.2"
DECK_URL = f"https://github.com/nextcloud-releases/deck/releases/download/v{DECK_VERSION}/deck-v{DECK_VERSION}.tar.gz"
COLOUR = "FF5733"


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
    _install(ctx, "deck", DECK_VERSION, DECK_URL)
    basic = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    api = ctx.base_url.rstrip("/") + "/index.php/apps/deck/api/v1.0"
    headers = {"Authorization": f"Basic {basic}", "OCS-APIRequest": "true", "Accept": "application/json"}

    def ask(method: str, path: str, body: dict[str, object] | None = None) -> dict[str, object]:
        status, answer = ctx.http(method, api + path, headers, body)
        if status != 200 or not isinstance(answer, dict):
            raise EnvError(f"Deck answered {method} {path} with HTTP {status}: {str(answer)[:200]}")
        return answer

    status, boards = ctx.first_answer(api + "/boards", headers)
    if status != 200 or not isinstance(boards, list):
        raise EnvError(f"Deck did not list its boards (HTTP {status})")
    if not any(board.get("title") == "Parity" for board in boards):
        board = ask("POST", "/boards", {"title": "Parity", "color": COLOUR})["id"]
        ask("POST", f"/boards/{board}/labels", {"title": "Parity", "color": COLOUR})
        cards = f"/boards/{board}/stacks/{ask('POST', f'/boards/{board}/stacks', {'title': 'To do', 'order': 1})['id']}/cards"
        card = ask("POST", cards, {"title": "Parity colour card", "type": "plain", "order": 1, "description": "Seeded card", "color": COLOUR})
        if card.get("color") != COLOUR:
            card = ask("PUT", f"{cards}/{card['id']}", {**card, "owner": ctx.username, "color": COLOUR})
        if card.get("color") != COLOUR:
            raise EnvError(f"the card did not get its colour: {str(card)[:200]}")
    ctx.log("  the board Parity is there, with the coloured card 'Parity colour card' in the list To do")
    return basic


SITES["nextcloud-deck-1887"] = DockerSite(
    name="nextcloud-deck-1887", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the Nextcloud address, the account name and the password in the Nextcloud app",
)
