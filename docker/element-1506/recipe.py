"""Account recipe for the element-1506 server (Synapse 1.21.2 with Element Web 1.7.13 behind one nginx).

The accounts are made as in docker/element-1757/recipe.py: registration is closed, Synapse's own register_new_matrix_user makes them with
the shared secret. As in the crawl repository's proof (harness/prove_element1506.py) a second, made-up account is in a room that is not
encrypted, so that there is somebody to mention. This Synapse cannot lift its limit of messages for one user; it lets ten through at once."""

import secrets
import time
import urllib.parse

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

MIRA, MIRA_NAME, ROOM = "mira", "Mira Holm", "Harbour crew"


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

    def quoted(name: str) -> str:
        return urllib.parse.quote(name, safe="")

    mine = user(ctx.username, ctx.password, "-a")
    mira = user(MIRA, secrets.token_urlsafe(18), "--no-admin")
    call("PUT", f"/_matrix/client/r0/profile/{quoted(f'@{MIRA}:parity.test')}/displayname", mira, {"displayname": MIRA_NAME})
    room = quoted(call("POST", "/_matrix/client/r0/createRoom", mine,
                       {"name": ROOM, "preset": "private_chat", "invite": [f"@{MIRA}:parity.test"]})["room_id"])
    call("POST", f"/_matrix/client/r0/rooms/{room}/join", mira, {})
    ctx.log(f"  made the accounts '{ctx.username}' and '{MIRA}' ({MIRA_NAME}); both are in the room {ROOM}, which has no message")
    return mine


SITES["element-1506"] = DockerSite(
    name="element-1506", ready_path="/_matrix/client/versions", first_start_s=300, make_account=make_account,
    sign_in="another homeserver: the address http://10.0.2.2:16330, then the user name and the password",
)
