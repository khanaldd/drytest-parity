"""Account recipe for the immich-4691 server (Immich 1.83.0).

A fresh Immich has no account. The recipe makes the first one (the administrator, tester@example.com), gives it an API key for the
probes and uploads three photos without a description (photos/, by upload.py). Returns the API key, which the tool sends as x-api-key."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

EMAIL = "tester@example.com"
PHOTOS = 3


def _account(ctx: SiteContext) -> str:
    api = ctx.base_url.rstrip("/") + "/api"
    login = {"email": EMAIL, "password": ctx.password}
    deadline = time.monotonic() + 240
    while True:  # the web server answers before the first start of the database is done
        try:
            status, answer = ctx.http("POST", api + "/auth/login", {}, login)
        except EnvError as error:
            status, answer = 0, str(error)
        if status == 201:
            break
        if time.monotonic() > deadline:
            raise EnvError(f"Immich did not sign '{EMAIL}' in (HTTP {status}): {str(answer)[:200]}")
        try:
            ctx.http("POST", api + "/auth/admin-sign-up", {}, {**login, "firstName": "Tester", "lastName": "Parity"})
        except EnvError:
            pass
        time.sleep(3)
    status, key = ctx.http("POST", api + "/api-key", {"Authorization": f"Bearer {answer['accessToken']}"}, {"name": "probes"})
    if status != 201:
        raise EnvError(f"Immich gave no API key (HTTP {status})")
    secret = str(key["secret"])
    headers = {"x-api-key": secret}
    ctx.compose("exec", "-T", "-e", f"IMMICH_KEY={secret}", "adapter", "python", "/adapter/upload.py")
    deadline = time.monotonic() + 120
    while True:  # the photos can be opened once their small pictures are made
        status, found = ctx.http("GET", api + "/asset", headers)
        if status == 200 and len(found) == PHOTOS and all(item.get("resized") for item in found):
            break
        if time.monotonic() > deadline:
            raise EnvError(f"the three photos are not ready (HTTP {status})")
        time.sleep(2)
    ctx.log("  the account has three photos without a description")
    return secret


SITES["immich-4691"] = DockerSite(
    name="immich-4691", ready_path="/api/server-info/ping", first_start_s=600, make_account=_account,
    sign_in="the server address, then the e-mail address tester@example.com and the password",
)
