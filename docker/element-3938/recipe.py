"""Account recipe for the element-3938 server (Synapse 1.41.1 with Element Web 1.8.2 behind one nginx).

Registration is closed; the test user is made as a server admin with Synapse's own register_new_matrix_user and the
shared secret from homeserver.yaml, then signs in through the client API for its access token. Synapse's message
rate limit (0.2 per second in the image's template) is lifted for that user with the admin API, because making a
space and a room sends many events in a few seconds. A user that exists already is not made again."""

import time
import urllib.parse

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

SERVER_NAME = "parity.test"


def _account(ctx: SiteContext) -> str:
    try:
        ctx.run("synapse", "register_new_matrix_user", "-u", ctx.username, "-p", ctx.password, "-a",
                "-c", "/data/homeserver.yaml", "http://localhost:8008")
    except EnvError as exc:
        if "already taken" not in str(exc) and "User ID already" not in str(exc):
            raise
    body = {"type": "m.login.password", "identifier": {"type": "m.id.user", "user": ctx.username},
            "password": ctx.password}
    token = ""
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and not token:
        status, reply = ctx.http("POST", ctx.base_url + "/_matrix/client/r0/login", {}, body)
        if status == 200 and isinstance(reply, dict) and isinstance(reply.get("access_token"), str):
            token = reply["access_token"]
        else:
            time.sleep(3)
    if not token:
        raise EnvError("Synapse did not let the test user sign in; see: ./servers.sh logs element-3938")
    user_id = urllib.parse.quote(f"@{ctx.username}:{SERVER_NAME}", safe="")
    status, _ = ctx.http("POST", ctx.base_url + f"/_synapse/admin/v1/users/{user_id}/override_ratelimit",
                         {"Authorization": f"Bearer {token}"}, {"messages_per_second": 0, "burst_count": 0})
    if status != 200:
        raise EnvError(f"Synapse did not lift the test user's rate limit (HTTP {status})")
    return token


SITES["element-3938"] = DockerSite(
    name="element-3938", ready_path="/_matrix/client/versions", first_start_s=600, make_account=_account,
    sign_in="another homeserver: the address http://10.0.2.2:9231, then the user name and the password",
)
