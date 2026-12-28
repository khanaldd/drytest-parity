"""Account recipe for the untare-56 server (Tandoor Recipes 1.5.10).

As for kitshn-451, which was checked by hand on 2026-12-10 (no Django shell is needed):

- A fresh Tandoor sends every page to /setup/. Its form (name, password, password_confirm; plus Django's CSRF
  token) makes the first user, a superuser. The recipe posts it with the generated password.
- The user signs in at /accounts/login/ (fields login, password). The first sign-in gives the user its own
  space ("tester's Space", group admin), so nothing else is needed for the API to work.
- With that session, POST /api/access-token/ {"expires", "scope": "read write"} returns a token of the form
  tda_...; the API takes it as "Authorization: Bearer <token>" (the header "Token <token>" is refused).
- A fresh server has NO meal types (GET /api/meal-type/ is empty; the web UI makes its own defaults when it is
  used, the API does not), so the recipe makes Breakfast, Lunch, Dinner and Snack: the task adds a meal to the
  meal plan for dinner, and the form needs a meal type to pick.

If the server already has the user (an earlier start whose token is lost), the setup page refuses to run
again; the recipe then only signs in and makes a new token. It refuses a server that already has a meal-plan
entry, since the probe reads all entries and an old one would be taken for this run's.
"""

import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

MEAL_TYPES = (("Breakfast", 0), ("Lunch", 1), ("Dinner", 2), ("Snack", 3))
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
    """Make the test account 'tester', its API token and the meal types; return the token."""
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
    status, plans = session.api("GET", "/api/meal-plan/", token=token)
    if status != 200 or not isinstance(plans, dict):
        raise EnvError(f"Tandoor did not list its meal plan with the new token (HTTP {status}: {plans})")
    if plans.get("count"):
        raise EnvError(f"Tandoor already has {plans['count']} meal-plan entries: the probe would read them as this "
                       f"run's; ./servers.sh reset {ctx.name} starts it from nothing")
    status, types = session.api("GET", "/api/meal-type/", token=token)
    if status != 200 or not isinstance(types, dict):
        raise EnvError(f"Tandoor did not list its meal types (HTTP {status}: {types})")
    have = {item.get("name") for item in types.get("results", []) if isinstance(item, dict)}
    for name, order in MEAL_TYPES:
        if name in have:
            continue
        status, made = session.api("POST", "/api/meal-type/", {"name": name, "order": order}, token=token)
        if status != 201:
            raise EnvError(f"Tandoor did not make the meal type '{name}' (HTTP {status}: {made})")
    ctx.log("  made the API token and the meal types " + ", ".join(name for name, _ in MEAL_TYPES))
    return token


SITES["untare-56"] = DockerSite(
    name="untare-56",
    ready_path="/accounts/login/",
    first_start_s=180,
    make_account=make_account,
    sign_in="Enter the server address 'http://10.0.2.2:14170', then sign in with the username 'tester' and the password.",
)
