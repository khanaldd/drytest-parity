"""Account recipe for the linkwarden-1617 server (Linkwarden 2.14.1): the account, the collection 'Reading Parity' and one saved link.

As in the crawl repository's proof (harness/prove_linkwarden1617.py) the account is registered over the API, and the link that is to be
changed is there already, in no collection of its own and without tags: this version of the app has no button for a new link, and the
report begins with "click on an existing link to edit it". There is no tag, so that none can be picked in place of a new one. The
probes read with the token of a sign-in, which Linkwarden keeps until it is taken back."""

import time
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

LINK = "https://example.com/parity-linkwarden-1617"
COLLECTION = "Reading Parity"


def _ask(ctx: SiteContext, method: str, path: str, auth: dict[str, str] | None = None, body: Any = None) -> tuple[int, Any]:
    """One call to Linkwarden, tried again for two minutes while the server does not answer: right after its first start its web
    server is there before the pages behind it are, and a busy computer makes that long (a sign-in timed out on 2026-12-28)."""
    deadline = time.monotonic() + 120
    while True:
        try:
            return ctx.http(method, ctx.base_url.rstrip("/") + "/api/v1" + path, auth, body)
        except EnvError:
            if time.monotonic() > deadline:
                raise
            time.sleep(3)


def _listed(ctx: SiteContext, path: str, auth: dict[str, str]) -> list[dict[str, Any]]:
    status, answer = _ask(ctx, "GET", path, auth)
    found = answer.get("response") if status == 200 and isinstance(answer, dict) else None
    if not isinstance(found, list):
        raise EnvError(f"Linkwarden did not list {path} (HTTP {status}: {str(answer)[:200]})")
    return found


def make_account(ctx: SiteContext) -> str:
    account = {"username": ctx.username, "password": ctx.password}
    status, answer = _ask(ctx, "POST", "/users", None, {"name": "Tester", **account})
    status, signed_in = _ask(ctx, "POST", "/session", None, {**account, "sessionName": "probes"})
    token = (signed_in.get("response") or {}).get("token") if isinstance(signed_in, dict) else None
    if not token:
        raise EnvError(f"Linkwarden did not make the account '{ctx.username}' (HTTP {status}: {str(answer)[:200]})")
    auth = {"Authorization": f"Bearer {token}"}
    if not any(made["name"] == COLLECTION for made in _listed(ctx, "/collections", auth)):
        _ask(ctx, "POST", "/collections", auth, {"name": COLLECTION})
    if not _listed(ctx, "/links?sort=0", auth):
        _ask(ctx, "POST", "/links", auth, {"url": LINK, "name": "Example Domain"})
    links = [(link["url"], link["name"], link["tags"]) for link in _listed(ctx, "/links?sort=0", auth)]
    if links != [(LINK, "Example Domain", [])] or not any(made["name"] == COLLECTION for made in _listed(ctx, "/collections", auth)):
        raise EnvError(f"Linkwarden does not start with the collection and the one link without tags: {links}")
    ctx.log(f"  made the account '{ctx.username}', its collection '{COLLECTION}' and one link without tags")
    return str(token)


SITES["linkwarden-1617"] = DockerSite(
    name="linkwarden-1617", ready_path="/login", first_start_s=420, make_account=make_account,
    sign_in="Change server: http://10.0.2.2:16110, then the user name 'tester' and the password",
)
