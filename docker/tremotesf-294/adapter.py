"""The probes' view of the two torrents of the tremotesf-294 server, as plain JSON.

Transmission's API takes a POST with a session id, which a probe (one GET) cannot send. GET /queue: the state of each torrent
(0 stopped, 3 waiting in the download queue, 4 downloading) and the size of the queue; GET /health answers once the server
does. It only reads."""

import json
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RPC = "http://transmission:9091/transmission/rpc"
SESSION = {"id": ""}


def ask(method, arguments):
    body = json.dumps({"method": method, "arguments": arguments}).encode()
    for _ in range(3):
        # Transmission answers only to the names it knows and to every IP address: the Host header names one.
        headers = {"Content-Type": "application/json", "Host": "127.0.0.1:9091", "X-Transmission-Session-Id": SESSION["id"]}
        try:
            with urllib.request.urlopen(urllib.request.Request(RPC, body, headers), timeout=10) as reply:
                answer = json.load(reply)
        except urllib.error.HTTPError as error:
            if error.code != 409:
                raise
            SESSION["id"] = error.headers.get("X-Transmission-Session-Id") or ""  # the first answer gives the id
            continue
        if answer.get("result") != "success":
            raise ValueError(f"Transmission answered {answer.get('result')}")
        return answer["arguments"]
    raise ValueError("Transmission did not accept its own session id")


def queue():
    states = {t["name"]: t["status"] for t in ask("torrent-get", {"fields": ["name", "status"]})["torrents"]}
    return {"active_status": states.get("parity-active"), "second_status": states.get("parity-second"),
            "torrents": len(states), "queue_size": ask("session-get", {})["download-queue-size"]}


PATHS = {"/health": lambda: {"version": ask("session-get", {})["version"]}, "/queue": queue}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        try:
            read = PATHS.get(self.path.split("?")[0])
            status, body = (200, read()) if read else (404, {"error": "unknown path"})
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
