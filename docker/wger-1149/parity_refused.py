"""Test server only: notes every workout log that wger refuses to store, for the tool's probe GET /parity/refused/.

Read only for the tool, and it changes no answer of wger: a refused entry leaves nothing in wger's own data, so without this
the probe could not tell an entry that was refused from one that was never sent."""

import json
import os

from django.http import JsonResponse

FILE = "/tmp/parity-refused.jsonl"


class RefusedLogs:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/parity/refused/":
            from rest_framework.authtoken.models import Token  # the apps are loaded by now

            if not Token.objects.filter(key=request.headers.get("Authorization", "").removeprefix("Token ")).exists():
                return JsonResponse({"detail": "no"}, status=403)
            lines = open(FILE, encoding="utf-8").read().splitlines() if os.path.exists(FILE) else []
            return JsonResponse({"results": [json.loads(line) for line in lines]})
        log = request.method in ("POST", "PUT", "PATCH") and request.path.startswith("/api/v2/workoutlog/")
        sent = request.body if log else b""
        answer = self.get_response(request)
        if log and answer.status_code >= 400 and answer.status_code not in (401, 403):
            try:
                body = json.loads(sent or b"{}")
            except ValueError:
                body = {}
            entry = {key: body.get(key) for key in ("exercise", "repetitions", "repetitions_unit", "weight", "weight_unit")}
            with open(FILE, "a", encoding="utf-8") as out:
                out.write(json.dumps({"status": answer.status_code, **entry}) + "\n")
        return answer
