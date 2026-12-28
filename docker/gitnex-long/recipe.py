"""Account recipe for the gitnex-long server (Forgejo 16.0.0, SQLite): the admin is made with the server's
own command line, its API token with the REST API (Basic authentication with the account's password)."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _account(ctx: SiteContext) -> str:
    # `forgejo` refuses to run as root, so the command runs as the image's 'git' user.
    ctx.compose(
        "exec", "-T", "-u", "git", "forgejo", "forgejo", "admin", "user", "create", "--username", ctx.username,
        "--password", ctx.password, "--email", ctx.email or f"{ctx.username}@example.test", "--admin",
        "--must-change-password=false",
    )
    basic = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    status, reply = ctx.http(
        "POST", f"{ctx.base_url}/api/v1/users/{ctx.username}/tokens", {"Authorization": f"Basic {basic}"},
        {"name": "parity", "scopes": ["all"]},
    )
    if status != 201 or not isinstance(reply, dict) or not reply.get("sha1"):
        raise EnvError(f"Forgejo did not make an API token (HTTP {status})")
    return str(reply["sha1"])


SITES["gitnex-long"] = DockerSite(
    name="gitnex-long", ready_path="/api/v1/version", first_start_s=240, make_account=_account,
    sign_in="the server address and the account's token",
)
