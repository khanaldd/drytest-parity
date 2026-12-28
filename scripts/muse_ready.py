"""Optional readiness check for a long-running benchmark on the local Muse gateway."""
from __future__ import annotations

import http.client
import json
import os
import time
from pathlib import Path
from urllib.parse import urlsplit

from parity.dotenv import load_env_file
from parity.errors import ConfigError


def _request(port, path, key=""):
    # Stay on loopback. Do not follow redirects with an Authorization header.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=7)
    try:
        connection.request("GET", path, headers={"Authorization": "Bearer " + key} if key else {})
        response = connection.getresponse()
        if response.status != 200:
            return response.status, {}
        data = json.loads(response.read(131072))
        return 200, data if isinstance(data, dict) else {}
    finally:
        connection.close()


def wait_for_muse(root, say, *, request=_request, sleep=time.sleep):
    """Check prior to a server reset or stage. Never log, guess or rotate a key."""
    marker = os.environ.get("PARITY_MUSE_READY_STATUS")
    if not marker:
        return
    endpoint = urlsplit(os.environ.get("PARITY_LLM_BASE_URL", ""))
    if (endpoint.scheme != "http" or endpoint.hostname != "127.0.0.1" or endpoint.username is not None
            or endpoint.path.rstrip("/") != "/v1" or not endpoint.port):
        raise ConfigError("The Muse readiness check requires the local gateway on 127.0.0.1.")
    model = os.environ.get("PARITY_LLM_MODEL", "")
    previous = ""
    denied = None
    path = Path(marker)
    while True:
        message = "Waiting for the local Muse gateway."
        try:
            config = {}
            env = root / ".env"
            direct = endpoint.port == 8787
            if not direct:
                load_env_file(env, config)
            # The local account endpoint doesn't require the private gateway key.
            key = "local" if direct else config.get("PARITY_LLM_API_KEY") or config.get("MUSE_API_KEY")
            if not key:
                message = "Waiting for a configured Muse key in Parity's .env."
            elif not direct and denied == (key, env.stat().st_mtime_ns):
                message = "Muse rejected the configured key. Waiting for an update to Parity's .env."
            else:
                status, health = request(endpoint.port, "/health")
                ready = (all(health.get(k) is True for k in ("ok", "browserRunning", "loggedIn", "composerReady"))
                         if direct else health.get("ready"))
                if status == 200 and ready:
                    status, results = request(endpoint.port, "/v1/models", "" if direct else key)
                    if status in (401, 403) and not direct:
                        denied = (key, env.stat().st_mtime_ns)
                        message = "Muse rejected the configured key. Waiting for an update to Parity's .env."
                    elif status == 200 and any(isinstance(x, dict) and x.get("id") == model
                                                for x in results.get("data") or []):
                        os.environ["PARITY_LLM_API_KEY"] = key
                        if previous:
                            say("Muse is ready. Continuing the queue.")
                        path.write_text("Ready", encoding="utf-8")
                        return
                    else:
                        message = "Waiting for the configured model at the local Muse gateway."
        except (OSError, ValueError, ConfigError, http.client.HTTPException):
            pass
        if message != previous:
            say(message)
            path.write_text(message, encoding="utf-8")
            previous = message
        sleep(15)
