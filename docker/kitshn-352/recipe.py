"""Start state of the kitshn-352 server (Tandoor Recipes 2.6.4): the account and one recipe with ignored foods.

The account and the token are made as in docker/kitshn-451/recipe.py (checked there by hand). As in the crawl repository's
proof (harness/prove_kitshn352.py), salt and water have "ignore for shopping" set, a setting of the food on the server that
the app cannot change; 'Parity Stew' holds them and three foods without it. The shopping list is empty."""

import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

# The foods of the recipe; True: "ignore for shopping" is set on the food.
FOODS = (("salt", True), ("water", True), ("flour", False), ("tomato", False), ("onion", False))
RECIPE = "Parity Stew"
TOKEN_EXPIRES = "2099-01-01T00:00:00Z"


class _Session:
    """A browser-like session: cookies kept, form posts with the CSRF token, JSON calls with the CSRF header."""

    def __init__(self, base_url: str) -> None:
        self.base = base_url.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _open(self, request: urllib.request.Request) -> tuple[int, str, str]:
        try:
            with self.opener.open(request, timeout=120) as reply:
                return reply.status, reply.geturl(), reply.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            return error.code, error.geturl(), error.read().decode("utf-8", "replace")

    @staticmethod
    def _open_plain(request: urllib.request.Request) -> tuple[int, str, str]:
        try:
            with urllib.request.urlopen(request, timeout=120) as reply:  # noqa: S310
                return reply.status, reply.geturl(), reply.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            return error.code, error.geturl(), error.read().decode("utf-8", "replace")

    def get(self, path: str) -> tuple[int, str, str]:
        return self._open(urllib.request.Request(self.base + path))

    def form(self, path: str, fields: dict[str, str]) -> tuple[int, str, str]:
        """Post a form; its CSRF token is read from the form's own page first."""
        _status, _url, page = self.get(path)
        found = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
        if not found:
            raise EnvError(f"Tandoor's page {path} has no CSRF token; it is not the page the recipe expects")
        body = urllib.parse.urlencode({"csrfmiddlewaretoken": found.group(1), **fields}).encode()
        return self._open(urllib.request.Request(
            self.base + path, body, {"Referer": self.base + path, "Content-Type": "application/x-www-form-urlencoded"}))

    def api(self, method: str, path: str, body: object = None, token: str = "") -> tuple[int, object]:
        headers = {"Content-Type": "application/json", "Referer": self.base + "/"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        else:
            headers["X-CSRFToken"] = next((c.value for c in self.jar if c.name == "csrftoken"), "")
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data, headers, method=method)
        # A call with the token carries no session cookie: with one, Tandoor signs the call in through the session
        # and asks for a CSRF token ("CSRF Failed: CSRF token missing", seen 2026-12-10).
        status, _url, text = self._open(request) if not token else self._open_plain(request)
        try:
            return status, json.loads(text) if text else None
        except ValueError:
            return status, text[:200]


def make_account(ctx: SiteContext) -> str:
    """Make the test account 'tester', its API token and the recipe; return the token."""
    session = _Session(ctx.base_url)
    status, url, _page = session.get("/")
    if "/setup/" in url:
        status, url, page = session.form("/setup/", {"name": ctx.username, "password": ctx.password,
                                                       "password_confirm": ctx.password})
        if status != 200 or "/accounts/login/" not in url:
            raise EnvError(f"Tandoor did not make the first user (HTTP {status}, ended at {url}): "
                           f"{re.sub(r'<[^>]+>', ' ', page)[:200]!r}")
        ctx.log(f"  made the first user '{ctx.username}' (a superuser) through /setup/")
    status, url, page = session.form("/accounts/login/", {"login": ctx.username, "password": ctx.password})
    if "/accounts/login/" in url:
        raise EnvError(f"Tandoor did not sign '{ctx.username}' in (HTTP {status}); the account on this server has "
                       f"another password: ./servers.sh reset {ctx.name} starts it from nothing")
    status, token_reply = session.api("POST", "/api/access-token/", {"expires": TOKEN_EXPIRES, "scope": "read write"})
    token = token_reply.get("token") if isinstance(token_reply, dict) else None
    if status != 201 or not token:
        raise EnvError(f"Tandoor did not make an API token (HTTP {status}: {token_reply})")
    for name, ignored in FOODS:
        status, made = session.api("POST", "/api/food/", {"name": name, "ignore_shopping": ignored}, token=token)
        if status not in (200, 201) or not isinstance(made, dict) or made.get("ignore_shopping") is not ignored:
            raise EnvError(f"Tandoor did not make the food '{name}' (HTTP {status}: {made})")
    ingredients = [{"food": {"name": name}, "unit": {"name": "g"}, "amount": 100, "note": ""} for name, _ in FOODS]
    status, made = session.api("POST", "/api/recipe/", {
        "name": RECIPE, "servings": 2, "steps": [{"instruction": "Cook everything together.", "ingredients": ingredients}]}, token=token)
    if status != 201:
        raise EnvError(f"Tandoor did not make the recipe '{RECIPE}' (HTTP {status}: {str(made)[:300]})")
    status, entries = session.api("GET", "/api/shopping-list-entry/", token=token)
    if status != 200 or not isinstance(entries, dict) or entries.get("count"):
        raise EnvError(f"the shopping list is not empty (HTTP {status}); ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  made the API token and the recipe {RECIPE} with 5 foods; salt and water are ignored for shopping")
    return token


SITES["kitshn-352"] = DockerSite(
    name="kitshn-352", ready_path="/accounts/login/", first_start_s=180, make_account=make_account,
    sign_in="Enter the server address 'http://10.0.2.2:12705', then sign in with the username 'tester' and the password.",
)
