"""Account recipe for the pinkt-335 server (linkding 1.36.0): the API token of the account the image makes.

linkding 1.36.0 uses the token table of Django REST framework, one token per user."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def make_account(ctx: SiteContext) -> str:
    script = ("from django.contrib.auth.models import User\n"
              "from rest_framework.authtoken.models import Token\n"
              f"print('PARITY_KEY=' + Token.objects.get_or_create(user=User.objects.get(username={ctx.username!r}))[0].key)\n")
    for line in ctx.run("linkding", "python", "manage.py", "shell", "-c", script).splitlines():
        if line.startswith("PARITY_KEY="):
            ctx.log(f"  made the API token of '{ctx.username}'")
            return line.split("=", 1)[1].strip()
    raise EnvError("linkding did not print an API token; its models may have changed")


SITES["pinkt-335"] = DockerSite(
    name="pinkt-335", ready_path="/login/", first_start_s=240, make_account=make_account,
    sign_in="the server address http://10.0.2.2:12130 and the API token",
)
