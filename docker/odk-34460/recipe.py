"""Account recipe for the odk-34460 server (ODK Central 2024.2.0).

Central's own code makes the user tester@example.test, who may do everything, and docker/odk-34460/adapter.py makes the project 'Parity' with the
form 'Distribution Monitoring 34460' (form.xml) and an access for the app. The token is this app access: the app's server address ends with it."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER = "http://127.0.0.1:16620"
USER = ("const { run } = require('./lib/task/task'); const { createUser, promoteUser } = require('./lib/task/account'); "
        "run(createUser('tester@example.test', process.env.TESTER_PASSWORD).then(() => promoteUser('tester@example.test')))")


def make_account(ctx: SiteContext) -> str:
    ctx.wait_for(ADAPTER + "/up")
    ctx.run("service", "node", "-e", USER)
    status, answer = ctx.http("POST", ADAPTER + "/start", {}, {})
    if status != 200 or not isinstance(answer, dict) or not answer.get("token"):
        raise EnvError(f"the form could not be put in (HTTP {status}): {str(answer)[:300]}")
    ctx.wait_for(ADAPTER + "/web-form", 90)  # without an address from Enketo the form cannot be filled in on the website
    ctx.log("  the project 'Parity' has the form 'Distribution Monitoring 34460'; nothing has been sent")
    return answer["token"]


SITES["odk-34460"] = DockerSite(
    name="odk-34460", ready_path="/version.txt", first_start_s=420, make_account=make_account,
    sign_in="Manually enter project details: the URL http://10.0.2.2:16120/v1/key/<token>/projects/1, without a user name and a password",
)
