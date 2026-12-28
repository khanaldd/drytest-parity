"""Account recipe for the collect-3033 server (ODK Central 2024.2.0).

Central's own code makes the user tester@example.test, who may do everything, and docker/collect-3033/adapter.py makes the project 'Parity' with the
form 'Household visit' (form.xml) and an access for the app. The token is this app access: the app's server address ends with it."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER = "http://127.0.0.1:15280"
USER = ("const { run } = require('./lib/task/task'); const { createUser, promoteUser } = require('./lib/task/account'); "
        "run(createUser('tester@example.test', process.env.TESTER_PASSWORD).then(() => promoteUser('tester@example.test')))")


def make_account(ctx: SiteContext) -> str:
    ctx.wait_for(ADAPTER + "/up")
    ctx.run("service", "node", "-e", USER)
    status, answer = ctx.http("POST", ADAPTER + "/start", {}, {})
    if status != 200 or not isinstance(answer, dict) or not answer.get("token"):
        raise EnvError(f"the form could not be put in (HTTP {status}): {str(answer)[:300]}")
    ctx.log("  the project 'Parity' has the form 'Household visit'; nothing has been sent")
    return answer["token"]


SITES["collect-3033"] = DockerSite(
    name="collect-3033", ready_path="/version.txt", first_start_s=420, make_account=make_account,
    sign_in="General Settings, Server: the URL http://10.0.2.2:14280/v1/key/<token>/projects/1, without a user name and a password",
)
