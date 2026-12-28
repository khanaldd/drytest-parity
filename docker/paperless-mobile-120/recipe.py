"""Account recipe for the paperless-mobile-120 server (Paperless-ngx 1.12.2): the API token and what a document can be filed under.

The image makes the account itself. As in the crawl repository's proof (harness/prove_paperlessmobile120.py): one correspondent,
one document type and one tag; no document."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

FILED_UNDER = (("correspondents", "Parity Receipts"), ("document_types", "Receipt"), ("tags", "parity-120"))


def make_account(ctx: SiteContext) -> str:
    base, token, status = ctx.base_url.rstrip("/") + "/api", "", 0
    deadline = time.monotonic() + 180
    while not token and time.monotonic() < deadline:
        status, answer = ctx.http("POST", base + "/token/", None, {"username": ctx.username, "password": ctx.password})
        token = str(answer.get("token") or "") if status == 200 and isinstance(answer, dict) else ""
        time.sleep(0 if token else 3)
    if not token:
        raise EnvError(f"Paperless gives '{ctx.username}' no API token (HTTP {status}); see: ./servers.sh logs {ctx.name}")
    headers = {"Authorization": f"Token {token}"}
    for kind, name in FILED_UNDER:
        status, made = ctx.http("POST", f"{base}/{kind}/", headers, {"name": name})
        if status != 201:
            raise EnvError(f"Paperless did not make '{name}' (HTTP {status}: {str(made)[:200]})")
    status, stored = ctx.http("GET", base + "/documents/", headers)
    if status != 200 or not isinstance(stored, dict) or stored.get("count"):
        raise EnvError(f"Paperless does not start without documents (HTTP {status}); ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log("  made the API token, one correspondent, one document type and one tag; no document is stored")
    return token


SITES["paperless-mobile-120"] = DockerSite(
    name="paperless-mobile-120", ready_path="/accounts/login/", first_start_s=400, make_account=make_account,
    sign_in="the server address http://10.0.2.2:12908, the user name 'tester' and the password",
)
