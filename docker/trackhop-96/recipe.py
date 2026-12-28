"""Create the Navidrome account and verify the six-song Trackhop fixture."""
import base64
import time

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def make_account(ctx: SiteContext) -> str:
    token = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    headers = {"Authorization": "Basic " + token}
    adapter = "http://127.0.0.1:19303"
    backend = "http://127.0.0.1:9303"
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            status, _ = ctx.http("GET", adapter + "/health", headers)
            if status != 200:
                ctx.http("POST", backend + "/auth/createAdmin", {}, {"username": ctx.username, "password": ctx.password})
            status, _ = ctx.http("POST", adapter + "/fixtures/playlist", headers)
            if status == 200:
                return token
        except EnvError:
            pass
        time.sleep(3)
    raise EnvError("Navidrome did not verify the six tracks and the shuffled Road playlist within 120 seconds")


SITES["trackhop-96"] = DockerSite(
    name="trackhop-96", ready_path="/", first_start_s=180, make_account=make_account,
    sign_in="Use the isolated Navidrome account when connecting the music service.",
)
