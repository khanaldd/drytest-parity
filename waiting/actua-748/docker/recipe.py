"""Account recipe for the actua-748 server (Actual Budget 26.9.0): the server gets its password, as on the website's first page.

Actual has no user names. There is no budget: the app or the website makes it. The probes go to reader.js, which signs in itself; the 'token'
is only a stand-in for the tool, which asks for one."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def make_account(ctx: SiteContext) -> str:
    status, answer = ctx.http("POST", ctx.base_url + "/account/bootstrap", {}, {"password": ctx.password})
    if status != 200 or not isinstance(answer, dict) or answer.get("status") != "ok":
        raise EnvError(f"Actual did not take its password (HTTP {status}): {str(answer)[:200]}")
    ctx.log("  the server has its password and no budget")
    return "none"


SITES["actua-748"] = DockerSite(
    name="actua-748", ready_path="/info", first_start_s=420, make_account=make_account,
    sign_in="Connect to Actual: the server's address and its password",
)
