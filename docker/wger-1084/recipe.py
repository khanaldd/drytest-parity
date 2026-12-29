"""Account recipe for the wger-1084 server (wger 2.4).

Registration is off; the account is made with the server's own Django shell, with an API token (wger's key for its REST API)
for the probes. The report starts from a routine that was trained on an earlier day, so that is made there too: one day with two
exercises of one set, and one logged set of each, three days ago at 07:31:17. No other set is logged at that second of the day, so
the probes can tell a set that was stored under the earlier workout's date. The admin account of a fresh wger (admin / adminadmin)
gets no usable password."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

_PYTHON = '''
import datetime
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.authtoken.models import Token
from wger.exercises.models import Translation
from wger.manager.models import Day, RepetitionsConfig, Routine, SetsConfig, Slot, SlotEntry, WeightConfig, WorkoutLog
for admin in User.objects.filter(username="admin"):
    admin.set_unusable_password(); admin.save()
user = User.objects.create_user("{username}", "{username}@example.test", "{password}")
today = datetime.date.today()
routine = Routine.objects.create(user=user, name="Strength", start=today - datetime.timedelta(days=7), end=today + datetime.timedelta(weeks=8))
earlier = timezone.make_aware(datetime.datetime.combine(today - datetime.timedelta(days=3), datetime.time(7, 31, 17)))
day = Day.objects.create(routine=routine, name="Full body", order=1)
for order, name in enumerate(("Bench Press", "Squats"), 1):
    exercise = Translation.objects.filter(name=name, language__short_name="en").order_by("id").first().exercise
    entry = SlotEntry.objects.create(slot=Slot.objects.create(day=day, order=order), exercise=exercise, order=1)
    for config, value in ((SetsConfig, 1), (RepetitionsConfig, 8), (WeightConfig, 40)):
        config.objects.create(slot_entry=entry, iteration=1, value=value)
    WorkoutLog.objects.create(user=user, exercise=exercise, routine=routine, slot_entry=entry, iteration=1, repetitions=8, weight=40, date=earlier)
print("PARITY_KEY=" + Token.objects.create(user=user).key)
'''


def _account(ctx: SiteContext) -> str:
    script = _PYTHON.replace("{username}", ctx.username).replace("{password}", ctx.password)
    output = ctx.run("web", "python3", "manage.py", "shell", "-c", script)
    for line in output.splitlines():
        if line.startswith("PARITY_KEY="):
            ctx.log("  the account has the routine Strength: a day Full body with Bench Press and Squats, trained three days ago")
            return line.split("=", 1)[1].strip()
    raise EnvError("wger did not print an API token")


SITES["wger-1084"] = DockerSite(
    name="wger-1084", ready_path="/api/v2/version/", first_start_s=1200, make_account=_account,
    sign_in="the app asks for the server's address, the user name and the password",
)
