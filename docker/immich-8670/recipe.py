"""Account recipe for the immich-8670 server (Immich 3.3.6).

A fresh Immich has no account. The recipe makes the first one (the administrator, tester@example.com), marks its welcome pages as
seen, because they are onboarding and not part of the task, and gives it an API key for the probes. The server has no photo: the
agents upload it, as the report says. Returns the API key, which the tool sends as x-api-key."""

import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

EMAIL = "tester@example.com"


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
            ctx.http("POST", api + "/auth/admin-sign-up", {}, {**login, "name": "Tester"})
        except EnvError:
            pass
        time.sleep(3)
    session = {"Authorization": f"Bearer {answer['accessToken']}"}
    ctx.http("PUT", api + "/users/me/onboarding", session, {"isOnboarded": True})
    ctx.http("POST", api + "/system-metadata/admin-onboarding", session, {"isOnboarded": True})
    # The server asks GitHub for its newest release and tells the app and the website of it: another page every month.
    status, settings = ctx.http("GET", api + "/system-config", session)
    if status == 200:
        check = {**settings["newVersionCheck"], "enabled": False}  # 3.x also has a channel here and wants it back
        status, answer = ctx.http("PUT", api + "/system-config", session, {**settings, "newVersionCheck": check})
    if status != 200:
        raise EnvError(f"Immich did not switch its version check off (HTTP {status}): {str(answer)[:200]}")
    status, key = ctx.http("POST", api + "/api-keys", session, {"name": "probes", "permissions": ["all"]})
    if status != 201:
        raise EnvError(f"Immich gave no API key (HTTP {status}): {str(key)[:200]}")
    status, found = ctx.http("POST", api + "/search/metadata", {"x-api-key": key["secret"]}, {"size": 5})
    if status != 200 or found["assets"]["items"]:
        raise EnvError(f"the account's photos are not an empty list (HTTP {status})")
    ctx.log("  the account is there, without a photo")
    return str(key["secret"])


SITES["immich-8670"] = DockerSite(
    name="immich-8670", ready_path="/api/server/ping", first_start_s=600, make_account=_account,
    sign_in="the server address, then the e-mail address tester@example.com and the password",
)
