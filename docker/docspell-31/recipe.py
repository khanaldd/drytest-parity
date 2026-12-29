"""Account recipe for the docspell-31 server (Docspell 0.34.0): the account and the address the phone uploads to; no document.

As in the crawl repository's proof (harness/prove_docspell31.py) the account is registered over the API and gets one source: Docspell Share
has no sign-in, it sends its files to a source's address. Docspell makes up a source's number, so the recipe gives this one the fixed name
that the task's text gives to the agent. The probes go to adapter.py; the tool wants a token, so it gets a random word nothing uses."""

import secrets
import time
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER = "http://127.0.0.1:18150"
SOURCE = "phone-upload"  # as in config/docspell-31/journeys.toml


def _sources(answer: Any) -> list[dict[str, Any]]:
    return [entry["source"] for entry in answer.get("items") or []] if isinstance(answer, dict) else []


def make_account(ctx: SiteContext) -> str:
    base = ctx.base_url.rstrip("/") + "/api/v1"
    ctx.http("POST", base + "/open/signup/register", None, {"collectiveName": ctx.username, "login": ctx.username, "password": ctx.password})
    signed_in: Any = None
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:  # a collective and a user of one name sign in by that name alone
        status, signed_in = ctx.http("POST", base + "/open/auth/login", None, {"account": ctx.username, "password": ctx.password})
        if status == 200 and isinstance(signed_in, dict) and signed_in.get("token"):
            break
        time.sleep(2)
    else:
        raise EnvError(f"Docspell did not make the account '{ctx.username}'")
    auth = {"X-Docspell-Auth": str(signed_in["token"])}
    if not _sources(ctx.http("GET", base + "/sec/source", auth)[1]):
        source = {"id": SOURCE, "abbrev": "phone", "description": "phone", "counter": 0, "enabled": True, "priority": "low", "created": 0,
                  "attachmentsOnly": False}
        status, answer = ctx.http("POST", base + "/sec/source", auth, {"source": source, "tags": []})
        if status != 200:
            raise EnvError(f"Docspell did not make the source (HTTP {status}: {str(answer)[:200]})")
        ctx.run("db", "psql", "-U", "docspell", "-d", "docspell", "-v", "ON_ERROR_STOP=1", "-c",
                f"UPDATE source SET sid = '{SOURCE}' WHERE abbrev = 'phone'")
    if [source.get("id") for source in _sources(ctx.http("GET", base + "/sec/source", auth)[1])] != [SOURCE]:
        raise EnvError(f"Docspell's source is not '{SOURCE}'")
    ctx.wait_for(ADAPTER + "/health", 180)
    status, items = ctx.http("GET", ADAPTER + "/items", {})
    if status != 200 or items != []:
        raise EnvError(f"Docspell does not start without documents (HTTP {status}: {str(items)[:200]})")
    ctx.log(f"  made the account '{ctx.username}' and its upload address; no document is there")
    return "unused-" + secrets.token_hex(8)


SITES["docspell-31"] = DockerSite(
    name="docspell-31", ready_path="/api/info/version", first_start_s=420, make_account=make_account,
    sign_in=f"no sign-in: the upload address http://10.0.2.2:17650/api/v1/open/upload/item/{SOURCE}",
)
