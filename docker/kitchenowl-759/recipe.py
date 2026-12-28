"""Account recipe for the kitchenowl-759 server (KitchenOwl backend 0.7.1, web 0.7.1).

Checked by hand on 2026-12-10 against a fresh server:

- The backend (uWSGI, port 5000) does not speak HTTP on the port published for it (9304: "empty reply"); the web
  container's nginx proxies /api to it (BACK_URL=app_kitchenowl_back:5000, which the compose file sets: the web image
  expects a service called 'back'). So the website, the API and the app all use port 9305.
- GET /api/onboarding is {"onboarding": true} until the first user exists. POST /api/onboarding {username, name,
  password, device} makes that user (an admin) and returns an access token.
- POST /api/auth/llt {device} with that token makes a long-lived token; the API takes it as "Authorization: Bearer
  <token>". It is the API key the tool saves.
- Nothing works without a household (the app and the website both ask for one first), so the recipe makes the
  household 'Test household' with POST /api/household {name}. On a fresh server it has the id 1, which the planner
  probe's path (/api/household/1/planner) relies on; any other id is an error.
- The planner is empty on a fresh server. A server whose planner already has entries is refused: the probe would
  read them as this run's (it keeps only those whose recipe name has the run's tag, but a server is started fresh).

The recipe 'Pasta {run_tag}' and the plan are made in the task, by the agents.

The backend must run in a UTC+X timezone (the compose file sets TZ=Europe/Amsterdam); the emulator must too, or the
buggy client sends a timestamp the server reads as the right date and there is no difference to find.
"""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

HOUSEHOLD = "Test household"
DEVICE = "parity"


def _call(ctx: SiteContext, method: str, path: str, body: dict | None = None, token: str = "") -> tuple[int, object]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return ctx.http(method, ctx.base_url.rstrip("/") + path, headers, body)


def make_account(ctx: SiteContext) -> str:
    """Make the test account 'tester', its long-lived token and the household; return the token."""
    deadline = time.monotonic() + 120
    while True:  # the web page answers before the backend behind it does
        status, onboarding = _call(ctx, "GET", "/api/onboarding")
        if status == 200 and isinstance(onboarding, dict):
            break
        if time.monotonic() > deadline:
            raise EnvError(f"KitchenOwl's backend did not answer GET /api/onboarding (HTTP {status}: {onboarding})")
        time.sleep(3)
    if onboarding.get("onboarding"):
        status, tokens = _call(ctx, "POST", "/api/onboarding", {"username": ctx.username, "name": "Tester",
                                                                 "password": ctx.password, "device": DEVICE})
        ctx.log(f"  made the first user '{ctx.username}' (an admin) through /api/onboarding")
    else:
        status, tokens = _call(ctx, "POST", "/api/auth", {"username": ctx.username, "password": ctx.password,
                                                           "device": DEVICE})
    access = tokens.get("access_token") if isinstance(tokens, dict) else None
    if status != 200 or not access:
        raise EnvError(f"KitchenOwl gave no access token (HTTP {status}: {tokens}); if the server has another "
                       f"password for '{ctx.username}': ./servers.sh reset {ctx.name} starts it from nothing")
    status, made = _call(ctx, "POST", "/api/auth/llt", {"device": DEVICE}, access)
    token = made.get("longlived_token") if isinstance(made, dict) else None
    if status != 200 or not token:
        raise EnvError(f"KitchenOwl did not make a long-lived token (HTTP {status}: {made})")
    status, households = _call(ctx, "GET", "/api/household", token=token)
    if status != 200 or not isinstance(households, list):
        raise EnvError(f"KitchenOwl did not list its households (HTTP {status}: {households})")
    house = next((h for h in households if isinstance(h, dict) and h.get("name") == HOUSEHOLD), None)
    if house is None:
        status, house = _call(ctx, "POST", "/api/household", {"name": HOUSEHOLD}, token)
        if status != 200 or not isinstance(house, dict) or "id" not in house:
            raise EnvError(f"KitchenOwl did not make the household '{HOUSEHOLD}' (HTTP {status}: {house})")
    if house.get("id") != 1:
        raise EnvError(f"the household '{HOUSEHOLD}' has the id {house.get('id')}, not 1: the planner probe reads "
                       f"/api/household/1/planner; ./servers.sh reset {ctx.name} starts it from nothing")
    status, planner = _call(ctx, "GET", "/api/household/1/planner", token=token)
    if status != 200 or not isinstance(planner, list):
        raise EnvError(f"KitchenOwl did not list its planner (HTTP {status}: {planner})")
    if planner:
        raise EnvError(f"the planner already has {len(planner)} entries: ./servers.sh reset {ctx.name} starts it "
                       "from nothing")
    ctx.log(f"  made the long-lived token and the household '{HOUSEHOLD}' (id 1)")
    return token


SITES["kitchenowl-759"] = DockerSite(
    name="kitchenowl-759",
    ready_path="/api/onboarding",
    first_start_s=180,
    make_account=make_account,
    sign_in="Enter the server address 'http://10.0.2.2:9305', then sign in with the username 'tester' and the password.",
)
