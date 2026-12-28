"""Account recipe for the paperless-mobile-303 server (Paperless-ngx 1.17.4): the API token and what a document can be filed under.

The image makes the account itself. As in the crawl repository's proof (harness/prove_paperlessmobile303.py): one correspondent,
one document type, one tag and the inbox tag, which Paperless gives to every new document; no document."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

FILED_UNDER = (("tags", {"name": "inbox", "is_inbox_tag": True}), ("tags", {"name": "household"}),
               ("correspondents", {"name": "Parity Energy"}), ("document_types", {"name": "Invoice"}))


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
    for kind, entry in FILED_UNDER:
        status, made = ctx.http("POST", f"{base}/{kind}/", headers, entry)
        if status != 201:
            raise EnvError(f"Paperless did not make '{entry['name']}' (HTTP {status}: {str(made)[:200]})")
    # The first reading of the documents loads Paperless's search index and can take longer than one request may (2026-12-23).
    status, stored, deadline = 0, None, time.monotonic() + 120
    while status != 200 and time.monotonic() < deadline:
        try:
            status, stored = ctx.http("GET", base + "/documents/", headers)
        except EnvError as error:
            ctx.log(f"  {error}; asking again")
    if status != 200 or not isinstance(stored, dict) or stored.get("count"):
        raise EnvError(f"Paperless does not start without documents (HTTP {status}); ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log("  made the API token, the inbox tag, one more tag, one correspondent and one document type; no document is stored")
    return token


SITES["paperless-mobile-303"] = DockerSite(
    name="paperless-mobile-303", ready_path="/accounts/login/", first_start_s=400, make_account=make_account,
    sign_in="the server address http://10.0.2.2:12501, the user name 'tester' and the password",
)
