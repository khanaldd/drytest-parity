"""Account recipe for the wger-790 server (wger 2.3).

Registration is off; the account is made with the server's own Django shell, with an API token (wger's key for its REST API)
for the probes. The routine that is trained is made there too: one day with two exercises of two sets. There is no workout session
and no logged set. The admin account of a fresh wger (admin / adminadmin) gets no usable password."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

_PYTHON = '''
import datetime
from django.contrib.auth.models import User
from rest_framework.authtoken.models import Token
from wger.exercises.models import Translation
from wger.manager.models import Day, RepetitionsConfig, Routine, SetsConfig, Slot, SlotEntry, WeightConfig
for admin in User.objects.filter(username="admin"):
    admin.set_unusable_password(); admin.save()
user = User.objects.create_user("{username}", "{username}@example.test", "{password}")
today = datetime.date.today()
routine = Routine.objects.create(user=user, name="Strength", start=today, end=today + datetime.timedelta(weeks=8))
day = Day.objects.create(routine=routine, name="Full body", order=1)
for order, name in enumerate(("Bench Press", "Squats"), 1):
    exercise = Translation.objects.filter(name=name, language__short_name="en").order_by("id").first().exercise
    entry = SlotEntry.objects.create(slot=Slot.objects.create(day=day, order=order), exercise=exercise, order=1)
    for config, value in ((SetsConfig, 2), (RepetitionsConfig, 8), (WeightConfig, 40)):
        config.objects.create(slot_entry=entry, iteration=1, value=value)
print("PARITY_KEY=" + Token.objects.create(user=user).key)
'''


def _account(ctx: SiteContext) -> str:
    script = _PYTHON.replace("{username}", ctx.username).replace("{password}", ctx.password)
    output = ctx.run("web", "python3", "manage.py", "shell", "-c", script)
    for line in output.splitlines():
        if line.startswith("PARITY_KEY="):
            ctx.log("  the account has the routine Strength: a day Full body with Bench Press and Squats, two sets each")
            return line.split("=", 1)[1].strip()
    raise EnvError("wger did not print an API token")


SITES["wger-790"] = DockerSite(
    name="wger-790", ready_path="/api/v2/version/", first_start_s=1200, make_account=_account,
    sign_in="the app asks for the server's address, the user name and the password",
)
