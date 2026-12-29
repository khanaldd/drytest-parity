"""Account recipe for the wger-576 server (wger between 2.3 and 2.4).

Registration is off; the account is made with the server's own Django shell, with an API token (wger's key for its REST API)
for the probes. A fresh wger has no ingredient and lets nobody but an administrator add one, so one is made there too (the food
values of the proof's). The nutrition plan is made in the task. The admin account of a fresh wger (admin / adminadmin) gets no
usable password."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

_PYTHON = '''
from django.contrib.auth.models import User
from rest_framework.authtoken.models import Token
from wger.core.models import Language
from wger.nutrition.models import Ingredient
for admin in User.objects.filter(username="admin"):
    admin.set_unusable_password(); admin.save()
user = User.objects.create_user("{username}", "{username}@example.test", "{password}")
Ingredient.objects.create(name="Rolled Oats", language=Language.objects.get(short_name="en"), energy=100, protein=10, carbohydrates=20,
    carbohydrates_sugar=5, fat=5, fat_saturated=1, fiber=3, sodium="0.1", license_author="tester")
print("PARITY_KEY=" + Token.objects.create(user=user).key)
'''


def _account(ctx: SiteContext) -> str:
    script = _PYTHON.replace("{username}", ctx.username).replace("{password}", ctx.password)
    output = ctx.run("web", "python3", "manage.py", "shell", "-c", script)
    for line in output.splitlines():
        if line.startswith("PARITY_KEY="):
            ctx.log("  the account has no nutrition plan; the ingredient Rolled Oats is there")
            return line.split("=", 1)[1].strip()
    raise EnvError("wger did not print an API token")


SITES["wger-576"] = DockerSite(
    name="wger-576", ready_path="/api/v2/version/", first_start_s=1200, make_account=_account,
    sign_in="the app asks for the server's address, the user name and the password",
)
