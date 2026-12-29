"""Asks every Muse account behind our gateways whether it answers, takes the key, and gives each request a new chat.

    muse_check.py HOST PORT ...      the key is read from PARITY_LLM_API_KEY; exit 1 when fewer than three can be used

Each account says a random word in one request and is asked for it in the next one, both with x-muse-thread: new.
Written as notes of a GitHub Actions job, without the key and without the network address."""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import secrets
import socket
import sys
import time
import urllib.error
import urllib.request


def call(address: str, body: dict | None = None, key: str = "", timeout: float = 90, account: str = "") -> tuple[int, dict, dict]:
    headers = {"content-type": "application/json", "x-muse-thread": "new", **({"authorization": f"Bearer {key}"} if key else {}),
               **({"x-muse-account": account} if account else {})}
    request = urllib.request.Request(address, json.dumps(body).encode() if body else None, headers)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310
            return reply.status, json.loads(reply.read() or b"{}"), {k.lower(): v for k, v in reply.headers.items()}
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read()).get("error", {}).get("message", ""), {}
        except (ValueError, AttributeError):
            return exc.code, {}, {}


def ask(root: str, account: str, key: str) -> tuple[bool, str]:
    word, took, texts = "kelp" + secrets.token_hex(3), [], []
    try:
        for question in (f"The code word is {word}. Reply with only the code word.",
                         "Which code word did I tell you a moment ago? Reply with only the code word, or with only the word NONE "
                         "if you see none in this chat."):
            begun = time.monotonic()
            status, reply, _ = call(root + "/v1/chat/completions", {"model": "muse-spark-1.3", "messages": [
                {"role": "user", "content": question}]}, key, account=account)
            took.append(f"{time.monotonic() - begun:.1f} s")
            if status != 200:
                return False, "the key is refused" if status == 401 else f"a question got HTTP {status} after {took[-1]}: {str(reply)[:160]}"
            texts.append(reply["choices"][0]["message"]["content"] or "")
    except Exception as exc:  # noqa: BLE001 - every account gets its line
        return False, f"no answer after {time.monotonic() - begun:.0f} s: {type(exc).__name__}"
    if word not in texts[0]:
        return False, f"a wrong answer: {texts[0][:60]!r}"
    return True, f"answers in {' and '.join(took)}, " + (
        "new chat for each request" if word not in texts[1] else "BUT THE NEXT REQUEST STILL KNEW THE WORD")


def look(host: str, port: str, key: str) -> list[tuple[str, bool, str]]:
    root = f"http://{host}:{port}"
    try:
        _, health, _ = call(root + "/health", timeout=20)
    except Exception as exc:  # noqa: BLE001 - every port gets its line
        said = re.sub(re.escape(host), "(server)", str(exc))[:120]
        if "refused" in said:
            said = "the computer answers, but nothing listens on this port of its Tailscale address"
        elif "timed out" in said:
            said = "no reply at all: an access rule of Tailscale or a firewall drops it"
        return [(port, False, said)]
    accounts = health.get("accounts", [])
    good = [str(a["port"]) for a in accounts if a.get("ready") and not a.get("duplicate")]
    rows = [(f"{port} account {a['port']}", False, "signed in twice" if a.get("duplicate") else "not signed in or not ready")
            for a in accounts if str(a["port"]) not in good]
    with concurrent.futures.ThreadPoolExecutor(max(1, len(good))) as pool:
        rows += [(f"{port} account {a}", *said) for a, said in zip(good, pool.map(lambda a: ask(root, a, key), good), strict=True)]
    return rows or [(port, False, "answers, but has no Muse account")]


def main() -> int:
    host, ports, key = sys.argv[1], sys.argv[2:], os.environ.get("PARITY_LLM_API_KEY", "")
    with concurrent.futures.ThreadPoolExecutor(len(ports)) as pool:
        rows = [row for part in pool.map(lambda port: look(host, port, key), ports) for row in part]
    text = [f"{name}: {'OK' if good else 'NOT OK'}, {said}" for name, good, said in rows]
    print("\n".join(text))
    ready = [name.split(" account ") for name, ok, _ in rows if ok]
    if ready:  # one account asked while the others rest: is the time above Muse's own, or the computer's with all at once?
        port, account = ready[0]
        text.append(f"{port} account {account} alone: {ask(f'http://{host}:{port}', account, key)[1]}")
    for port in ("8787", "9999"):  # an account's own port, which must stay closed, and one nobody uses: what does "no" look like here?
        try:
            socket.create_connection((host, int(port)), 8).close()
            text.append(f"for comparison, port {port}: OPEN" + (", but it checks no key and should be closed" if port == "8787" else ""))
        except OSError as exc:
            text.append(f"for comparison, port {port}: {'refused' if isinstance(exc, ConnectionRefusedError) else 'no reply'}")
    good = sum(ok for _, ok, _ in rows)
    print(f"::{'notice' if good >= 3 else 'error'} title=Muse::{good} accounts can be used%0A" + "%0A".join(text))
    return 0 if good >= 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
