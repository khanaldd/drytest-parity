"""Account recipe for the moememos-399 server (Memos 0.30.0): the first user, over the API, and an access token.

The first user of a new server may be made without a sign-in and becomes its administrator. The access token the sign-in
returns lasts minutes, so the recipe makes a personal one that does not expire: the probes and the app use it (the app asks
for an access token)."""

from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _token(answer: Any, name: str) -> str:
    return str(answer.get(name) or "") if isinstance(answer, dict) else ""


def make_account(ctx: SiteContext) -> str:
    base = ctx.base_url.rstrip("/") + "/api/v1"
    status, made = ctx.http("POST", base + "/users", None, {"username": ctx.username, "password": ctx.password, "role": "ADMIN", "state": "NORMAL"})
    if status not in (200, 201):
        raise EnvError(f"Memos did not make the first user (HTTP {status}: {made})")
    status, answer = ctx.http("POST", base + "/auth/signin", None,
                              {"passwordCredentials": {"username": ctx.username, "password": ctx.password}})
    session = _token(answer, "accessToken")
    if not session:
        raise EnvError(f"Memos did not sign '{ctx.username}' in (HTTP {status})")
    status, answer = ctx.http("POST", f"{base}/{made['name']}/personalAccessTokens", {"Authorization": f"Bearer {session}"},
                              {"description": "parity", "expiresInDays": 0})
    token = _token(answer, "token")
    if not token:
        raise EnvError(f"Memos did not make a personal access token (HTTP {status})")
    status, stored = ctx.http("GET", base + "/attachments", {"Authorization": f"Bearer {token}"})
    if status != 200 or not isinstance(stored, dict) or stored.get("attachments"):
        raise EnvError(f"Memos does not start without files (HTTP {status}); ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  made the first user '{ctx.username}' and its access token; no memo and no file is stored")
    return token


SITES["moememos-399"] = DockerSite(
    name="moememos-399", ready_path="/", first_start_s=120, make_account=make_account,
    sign_in="the host http://10.0.2.2:12132 and the access token",
)
