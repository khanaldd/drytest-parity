"""Account recipe for the seadroid-901 server (Seafile 9.0.10): the API token and one library with a folder and a file.

The image makes the account itself (SEAFILE_ADMIN_EMAIL and SEAFILE_ADMIN_PASSWORD in the compose file). As in the crawl repository's
proof (harness/prove_seadroid901.py) the library 'Parity901' holds the folder 'ParityFolder901' with an empty text file: the report
shares a file that is there. No share link exists; the agents make it. Seafile keeps the token until it is taken back."""

import time
import urllib.parse
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError
from parity.state import FormBody

ADAPTER = "http://127.0.0.1:17910"
LIBRARY, FOLDER, FILE = "Parity901", "ParityFolder901", "report-parity901.txt"


def _call(ctx: SiteContext, method: str, path: str, headers: dict[str, str], form: dict[str, str] | None = None) -> Any:
    status, answer = ctx.http(method, ctx.base_url.rstrip("/") + path, headers, None if form is None else FormBody(form))
    if status not in (200, 201):
        raise EnvError(f"Seafile did not do {method} {path.split('?')[0]} (HTTP {status}: {str(answer)[:200]})")
    return answer


def make_account(ctx: SiteContext) -> str:
    token, status, deadline = "", 0, time.monotonic() + 420
    while not token:  # the web server answers before the account is made at the end of the first start
        try:
            status, answer = ctx.http("POST", ctx.base_url.rstrip("/") + "/api2/auth-token/", None,
                                      FormBody({"username": ctx.email, "password": ctx.password}))
        except EnvError:
            status, answer = 0, None
        token = str(answer.get("token") or "") if status == 200 and isinstance(answer, dict) else ""
        if not token:
            if time.monotonic() > deadline:
                raise EnvError(f"Seafile gives '{ctx.email}' no API token (HTTP {status}); see: ./servers.sh logs {ctx.name}")
            time.sleep(30 if status == 429 else 5)
    headers = {"Authorization": f"Token {token}"}
    library = next((repo["id"] for repo in _call(ctx, "GET", "/api2/repos/", headers) if repo["name"] == LIBRARY), "")
    if not library:
        library = str(_call(ctx, "POST", "/api2/repos/", headers, {"name": LIBRARY})["repo_id"])
    place = urllib.parse.quote(f"/{FOLDER}")
    if not any(entry["name"] == FOLDER for entry in _call(ctx, "GET", f"/api2/repos/{library}/dir/?p=/", headers)):
        _call(ctx, "POST", f"/api2/repos/{library}/dir/?p={place}", headers, {"operation": "mkdir"})
    if not any(entry["name"] == FILE for entry in _call(ctx, "GET", f"/api2/repos/{library}/dir/?p={place}", headers)):
        _call(ctx, "POST", f"/api2/repos/{library}/file/?p={place}/{FILE}", headers, {"operation": "create"})
    stored = [entry["name"] for entry in _call(ctx, "GET", f"/api2/repos/{library}/dir/?p={place}", headers)]
    if stored != [FILE]:
        raise EnvError(f"Seafile's folder '{FOLDER}' does not hold the one file: {stored}")
    ctx.wait_for(ADAPTER + "/health", 60)
    for view in ("/links", "/replaced"):
        status, answer = ctx.http("GET", ADAPTER + view, headers)
        if status != 200 or answer != []:
            raise EnvError(f"Seafile does not start without a share link (HTTP {status}: {str(answer)[:200]}); "
                           f"./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  took the API token; the library '{LIBRARY}' holds '{FOLDER}/{FILE}', without a share link")
    return token


SITES["seadroid-901"] = DockerSite(
    name="seadroid-901", ready_path="/accounts/login/", first_start_s=900, make_account=make_account,
    sign_in="Add account, Other Seafile Server: http://10.0.2.2:17410, the email 'tester@example.com' and the password",
)
