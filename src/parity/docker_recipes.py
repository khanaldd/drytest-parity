"""Account recipes of the Docker test servers (registered in dockersites.SITES).

Each recipe creates the test account's API credential through the server's own command line or
API, and returns it. The tool stores it in <state>/servers.env; it is never printed.
"""

from __future__ import annotations

from .dockersites import SITES, DockerSite, SiteContext
from .errors import EnvError


def _linkding_account(ctx: SiteContext) -> str:
    """linkding makes the admin from LD_SUPERUSER_* at start-up; its API token comes from its own model."""
    script = (
        "from bookmarks.models import ApiToken\n"
        "from django.contrib.auth.models import User\n"
        f"user = User.objects.get(username={ctx.username!r})\n"
        "token = ApiToken.objects.filter(user=user).first() or ApiToken.objects.create(user=user, name='parity')\n"
        "print('PARITY_KEY=' + token.key)\n"
    )
    output = ctx.run("linkding", "python", "manage.py", "shell", "-c", script)
    for line in output.splitlines():
        if line.startswith("PARITY_KEY="):
            return line.split("=", 1)[1].strip()
    raise EnvError("linkding did not print an API token; its models may have changed")


SITES["linkding"] = DockerSite(
    name="linkding", ready_path="/login/", first_start_s=240, make_account=_linkding_account,
    sign_in="the server address and the API token (Settings > Integrations in the website)",
)
