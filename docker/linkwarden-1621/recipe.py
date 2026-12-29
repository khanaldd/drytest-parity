"""Account recipe for the linkwarden-1621 server (Linkwarden 2.17.0): the account, without any link.

The page that was saved before is not put on the server here: the bug needs that the app itself got it from Chrome, so sharing both pages
is part of the task. The probes go to adapter.py, which holds the account itself; the tool wants a token, so it gets a random word nothing
uses."""

import secrets
import time
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER = "http://127.0.0.1:16650"


def make_account(ctx: SiteContext) -> str:
    deadline = time.monotonic() + 120
    answer: Any = None
    while True:  # right after the first start the web server is there before the pages behind it are
        try:
            status, answer = ctx.http("POST", ctx.base_url.rstrip("/") + "/api/v1/users", None,
                                      {"name": "Tester", "username": ctx.username, "password": ctx.password})
        except EnvError as exc:
            status, answer = 0, str(exc)
        if status and status < 500:
            break
        if time.monotonic() > deadline:
            raise EnvError(f"Linkwarden did not make the account '{ctx.username}' (HTTP {status}: {str(answer)[:200]})")
        time.sleep(3)
    ctx.wait_for(ADAPTER + "/health", 120)
    status, saved = ctx.http("GET", ADAPTER + "/pages", {})
    if status != 200 or saved != []:
        raise EnvError(f"Linkwarden does not start without links (HTTP {status}: {str(saved)[:200]})")
    ctx.log(f"  made the account '{ctx.username}'; no link is saved")
    return "unused-" + secrets.token_hex(8)


SITES["linkwarden-1621"] = DockerSite(
    name="linkwarden-1621", ready_path="/login", first_start_s=420, make_account=make_account,
    sign_in="Change server: http://10.0.2.2:16150, then the user name 'tester' and the password",
)
