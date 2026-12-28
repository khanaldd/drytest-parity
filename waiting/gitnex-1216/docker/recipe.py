"""Account recipe for the gitnex-1216 server (Gitea 1.17.3, SQLite): the account is made with the server's own command line, its API token with
the REST API (Basic authentication with the account's password). There is no repository yet."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _account(ctx: SiteContext) -> str:
    # `gitea` refuses to run as root, so the command runs as the image's 'git' user.
    ctx.compose("exec", "-T", "-u", "git", "gitea", "gitea", "admin", "user", "create", "--username", ctx.username, "--password", ctx.password,
                "--email", f"{ctx.username}@example.test", "--admin", "--must-change-password=false")
    basic = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    status, reply = ctx.http("POST", f"{ctx.base_url}/api/v1/users/{ctx.username}/tokens", {"Authorization": f"Basic {basic}"}, {"name": "parity"})
    if status != 201 or not isinstance(reply, dict) or not reply.get("sha1"):
        raise EnvError(f"Gitea did not make an API token (HTTP {status})")
    ctx.log("  the account has no repository yet")
    return str(reply["sha1"])


SITES["gitnex-1216"] = DockerSite(
    name="gitnex-1216", ready_path="/api/v1/version", first_start_s=240, make_account=_account,
    sign_in="the protocol http, the server's address, the user name and the password (or the access token)",
)
