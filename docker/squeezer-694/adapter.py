"""The probes' view of the media server's alarms, as plain JSON.

The server's own API is one POST address, which a probe (one GET) cannot use. GET /alarms: the alarms of every player, with
the time in seconds after midnight as stored and as a clock time; GET /health answers once a player is connected."""

import json
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def ask(player, *words):
    body = json.dumps({"id": 1, "method": "slim.request", "params": [player, list(words)]}).encode()
    request = urllib.request.Request("http://lms:9000/jsonrpc.js", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return json.loads(reply.read()).get("result", {})


def players():
    return ask("", "players", "0", "10").get("players_loop", [])


def health(_headers):
    if not players():
        raise RuntimeError("no player is connected yet")
    return {"ok": True}


def alarms(_headers):
    found = []
    for player in players():
        for alarm in ask(player["playerid"], "alarms", "0", "50", "filter:all").get("alarms_loop", []):
            seconds = int(alarm["time"])
            found.append({"time_s": seconds, "clock": f"{seconds // 3600:02}:{seconds // 60 % 60:02}",
                          "enabled": str(alarm.get("enabled", ""))})
    return sorted(found, key=lambda alarm: alarm["time_s"])


PATHS = {"/health": health, "/alarms": alarms}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        try:
            read = PATHS.get(self.path.split("?")[0])
            status, body = (200, read(self.headers)) if read else (404, {"error": "unknown path"})
        except Exception as exc:  # noqa: BLE001 - the server is not ready or answered an error
            status, body = 502, {"error": str(exc)}
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
