"""Test server only: notes the time each client meant for a nutrition diary entry, for the tool's probe GET /parity/diary/.

wger keeps only the moment it understood. The entry's own answer cannot show whether that is the moment the client meant, and the
moment depends on when the run is made. So this notes the time as it was sent. A time with its zone means itself; a time without a
zone is the clock of the device that sent it (PHONE_ZONE, the phone's zone in config/wger-576/service.toml). "hours_off" is the
stored moment less the meant one, in hours: 0 when they agree. It is read only for the tool and changes no answer of wger."""

import datetime
import json
import os
from zoneinfo import ZoneInfo

from django.http import JsonResponse

FILE = "/tmp/parity-diary.jsonl"
PATH = "/api/v2/nutritiondiary/"


def _meant(sent):
    moment = datetime.datetime.fromisoformat(str(sent).replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=ZoneInfo(os.environ["PHONE_ZONE"]))


class DiaryTimes:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/parity/diary/":
            return self._list(request)
        writes = request.method in ("POST", "PUT", "PATCH") and request.path.startswith(PATH)
        sent = request.body if writes else b""
        answer = self.get_response(request)
        if writes and answer.status_code < 300:
            try:
                body, stored = json.loads(sent), json.loads(answer.content)
                line = {"id": stored["id"], "sent": body["datetime"]}
            except (ValueError, KeyError, TypeError):
                return answer
            with open(FILE, "a", encoding="utf-8") as out:
                out.write(json.dumps(line) + "\n")
        return answer

    @staticmethod
    def _list(request):
        from rest_framework.authtoken.models import Token  # the apps are loaded by now
        from wger.nutrition.models import LogItem

        token = Token.objects.filter(key=request.headers.get("Authorization", "").removeprefix("Token ")).first()
        if token is None:
            return JsonResponse({"detail": "no"}, status=403)
        lines = open(FILE, encoding="utf-8").read().splitlines() if os.path.exists(FILE) else []
        sent = {entry["id"]: entry["sent"] for entry in map(json.loads, lines)}
        rows = []
        for item in LogItem.objects.filter(plan__user=token.user).order_by("id"):
            off = None
            if item.id in sent:
                off = round((item.datetime - _meant(sent[item.id])).total_seconds() / 3600, 1)
            rows.append({"ingredient": item.ingredient.name, "amount": str(item.amount), "datetime": item.datetime.isoformat(),
                         "sent": sent.get(item.id), "hours_off": off})
        return JsonResponse({"results": rows})
