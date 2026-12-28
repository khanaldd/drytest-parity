"""Lists the issues of every repository with their labels for the probes.

GET /issues: repository, title, labels and their number of every issue. GET /labels: repository and name of every label.
Both pass the caller's own Authorization header on. GET /health: Gitea's answer about the signed-in user."""

import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def ask(path, header):
    request = urllib.request.Request("http://gitea:3000/api/v1" + path, headers={"Authorization": header, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        return json.load(answer)


def repositories(header):
    return [item["full_name"] for item in ask("/repos/search?limit=50", header)["data"]]


def issues(header):
    found = []
    for name in repositories(header):
        for item in ask(f"/repos/{name}/issues?state=all&type=issues&limit=50", header):
            labels = sorted(label["name"] for label in item.get("labels") or [])
            found.append({"repository": name, "title": item["title"], "labels": labels, "number_of_labels": len(labels)})
    return found


def labels(header):
    return [{"repository": name, "name": item["name"]} for name in repositories(header) for item in ask(f"/repos/{name}/labels?limit=50", header)]


def health(header):
    return ask("/user", header)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the name http.server calls
        view = {"/issues": issues, "/labels": labels, "/health": health}.get(self.path.split("?")[0])
        try:
            status, found = (200, view(self.headers.get("Authorization") or "")) if view else (404, {"error": "unknown path"})
        except Exception as error:  # noqa: BLE001 - Gitea is still starting, or refused
            status, found = getattr(error, "code", 502), {"error": f"{type(error).__name__}: {error}"[:300]}
        data = json.dumps(found).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ["ADAPTER_PORT"])), Handler).serve_forever()
