"""Account recipe for the element-4735 server (Synapse 1.50.1 with Element Web 1.10.1 behind one nginx).

The account is made as in docker/element-3938/recipe.py: registration is closed, Synapse's own register_new_matrix_user makes it with
the shared secret. There is no room yet: making one is part of the task."""

import time
import urllib.parse

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

def make_account(ctx: SiteContext) -> str:
    base = ctx.base_url.rstrip("/")

    def call(method: str, path: str, token: str, body: dict | None = None) -> dict:
        status, answer = ctx.http(method, base + path, {"Authorization": f"Bearer {token}"}, body)
        if status != 200 or not isinstance(answer, dict):
            raise EnvError(f"Synapse refused {method} {path.split('?')[0]} (HTTP {status}: {str(answer)[:200]})")
        return answer

    def user(name: str, password: str, *rights: str) -> str:
        ctx.run("synapse", "register_new_matrix_user", "-u", name, "-p", password, *rights, "-c", "/data/homeserver.yaml",
                "http://localhost:8008")
        body = {"type": "m.login.password", "identifier": {"type": "m.id.user", "user": name}, "password": password}
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            status, reply = ctx.http("POST", base + "/_matrix/client/r0/login", {}, body)
            if status == 200 and isinstance(reply, dict) and isinstance(reply.get("access_token"), str):
                return reply["access_token"]
            time.sleep(3)
        raise EnvError(f"Synapse did not let '{name}' sign in; see: ./servers.sh logs {ctx.name}")

    mine = user(ctx.username, ctx.password, "-a")
    quoted = urllib.parse.quote(f"@{ctx.username}:parity.test", safe="")  # the image's limit is one message in five seconds
    call("POST", f"/_synapse/admin/v1/users/{quoted}/override_ratelimit", mine, {"messages_per_second": 0, "burst_count": 0})
    ctx.log(f"  made the account '{ctx.username}'; it is in no room")
    return mine


SITES["element-4735"] = DockerSite(
    name="element-4735", ready_path="/_matrix/client/versions", first_start_s=300, make_account=make_account,
    sign_in="another homeserver: the address http://10.0.2.2:14240, then the user name and the password",
)
