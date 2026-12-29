"""Asks every Muse gateway in our network whether it answers, takes the key, and gives each request a new chat.

    muse_check.py HOST PORT ...      the key is read from PARITY_LLM_API_KEY; exit 1 when fewer than three can be used

Each account says a random word in one request and is asked for it in the next one, both with x-muse-thread: new.
Written as notes of a GitHub Actions job, without the key and without the network address."""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.request


def call(address: str, body: dict | None = None, key: str = "", timeout: float = 90) -> tuple[int, dict, dict]:
    headers = {"content-type": "application/json", "x-muse-thread": "new", **({"authorization": f"Bearer {key}"} if key else {})}
    request = urllib.request.Request(address, json.dumps(body).encode() if body else None, headers)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310
            return reply.status, json.loads(reply.read() or b"{}"), {k.lower(): v for k, v in reply.headers.items()}
    except urllib.error.HTTPError as exc:
        return exc.code, {}, {}


def look(host: str, port: str, key: str) -> tuple[bool, str]:
    root = f"http://{host}:{port}"
    try:
        _, health, _ = call(root + "/health", timeout=30)
        ready = [str(a["port"]) for a in health.get("accounts", []) if a.get("ready") and not a.get("duplicate")]
        if not ready:
            return False, "answers, but no Muse account is signed in"
        status, _, _ = call(root + "/v1/models", key=key, timeout=30)
        if status != 200:
            return False, f"account {' '.join(ready)} ready, but the key is refused (HTTP {status})"
        word, took = "kelp" + secrets.token_hex(3), []
        texts = []
        for question in (f"The code word is {word}. Reply with only the code word.",
                         "Which code word did I tell you a moment ago? Reply with only the code word, or with only the word NONE "
                         "if you see none in this chat."):
            begun = time.monotonic()
            status, reply, _ = call(root + "/v1/chat/completions", {"model": "muse-spark-1.3", "messages": [
                {"role": "user", "content": question}]}, key)
            took.append(f"{time.monotonic() - begun:.1f} s")
            if status != 200:
                return False, f"account {' '.join(ready)} ready, but a question got HTTP {status}"
            texts.append(reply["choices"][0]["message"]["content"] or "")
        if word not in texts[0]:
            return False, f"account {' '.join(ready)}: a wrong answer: {texts[0][:60]!r}"
        fresh = "new chat for each request" if word not in texts[1] else "THE NEXT REQUEST STILL KNEW THE WORD"
        return True, (f"account {' '.join(ready)}, answers in {' and '.join(took)}, {fresh}, "
                      f"gateway {'with' if health.get('fresh') else 'without'} --fresh")
    except Exception as exc:  # noqa: BLE001 - every port gets its line
        return False, re.sub(re.escape(host), "(server)", f"no answer: {type(exc).__name__} {exc}")[:160]


def main() -> int:
    host, ports, key = sys.argv[1], sys.argv[2:], os.environ.get("PARITY_LLM_API_KEY", "")
    with concurrent.futures.ThreadPoolExecutor(len(ports)) as pool:
        rows = list(zip(ports, pool.map(lambda port: look(host, port, key), ports), strict=True))
    text = [f"{port}: {'OK' if good else 'NOT OK'}, {said}" for port, (good, said) in rows]
    print("\n".join(text))
    good = sum(ok for _, (ok, _) in rows)
    print(f"::{'notice' if good == len(ports) else 'error'} title=Muse::{good} of {len(ports)} can be used%0A" + "%0A".join(text))
    return 0 if good >= 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
