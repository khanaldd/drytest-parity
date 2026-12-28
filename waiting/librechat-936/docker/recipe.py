"""Account recipe for the librechat-936 server (LibreChat 0.8.9).

LibreChat's own create-user script makes tester@example.test, and docker/librechat-936/adapter.py makes eleven simple agents as this user: the
report needs more than ten agents to pick from, and making them in the run would take about 40 steps that have nothing to do with it.
The probes go to the adapter, which signs in itself; the 'token' is only a stand-in for the tool, which asks for one."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER = "http://127.0.0.1:15330"


def make_account(ctx: SiteContext) -> str:
    # The password stays in the container's own environment.
    ctx.run("api", "sh", "-c", 'npm run --silent create-user -- tester@example.test Tester tester "$TESTER_PASSWORD" --email-verified=true')
    ctx.wait_for(ADAPTER + "/health")
    status, answer = ctx.http("POST", ADAPTER + "/start", {}, {})
    if status != 200 or answer.get("agents") != 11:
        raise EnvError(f"the agents could not be made (HTTP {status}): {str(answer)[:300]}")
    ctx.log("  the account has 11 simple agents (Booking to Transport); none has subagents")
    return "none"


SITES["librechat-936"] = DockerSite(
    name="librechat-936", ready_path="/health", first_start_s=600, make_account=make_account,
    sign_in="the server's address, then the email address and the password; the app warns once about http",
)
