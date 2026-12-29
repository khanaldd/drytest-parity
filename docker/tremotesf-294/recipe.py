"""Start state of the tremotesf-294 server (Transmission 4.0.5): the full download queue that the report speaks of.

As in the crawl repository's proof (harness/prove_tremotesf294.py): one torrent may download at a time, a torrent without peers
counts too, "parity-active" downloads and "parity-second" is stopped (for a torrent that already waits in the queue the app
offers no "Start now"). Both torrents are made up here: private, without a tracker, with random-looking checksums, so nobody has
them and nothing can ever load. Magnet links would not do, as torrents without their file list go past the queue. Peer search is
off. The server has no account; the tool wants a token, so it gets a random word nothing uses."""

import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.request
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

QUEUE = {"download-queue-enabled": True, "download-queue-size": 1, "queue-stalled-enabled": False,
         "dht-enabled": False, "pex-enabled": False, "lpd-enabled": False}
STOPPED, DOWNLOADING = 0, 4


def bencode(value: Any) -> bytes:
    if isinstance(value, int):
        return b"i%de" % value
    if isinstance(value, bytes):
        return b"%d:%s" % (len(value), value)
    return b"d" + b"".join(bencode(key) + bencode(value[key]) for key in sorted(value)) + b"e"


def torrent_file(name: str) -> str:
    """A made-up torrent of 1 MiB as torrent-add wants it."""
    piece, total = 16384, 1048576
    pieces = b"".join(hashlib.sha1(f"parity-made-up-{name}-{i}".encode()).digest() for i in range(total // piece))  # noqa: S324
    info = {b"name": name.encode(), b"piece length": piece, b"pieces": pieces, b"length": total, b"private": 1}
    return base64.b64encode(bencode({b"info": info, b"created by": b"parity-made-up"})).decode()


def ask(ctx: SiteContext, method: str, arguments: dict[str, Any]) -> dict[str, Any]:
    url = ctx.base_url.rstrip("/") + "/transmission/rpc"
    body = json.dumps({"method": method, "arguments": arguments}).encode()
    session = ""
    for _ in range(30):
        request = urllib.request.Request(url, body, {"Content-Type": "application/json", "X-Transmission-Session-Id": session})
        try:
            with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
                answer = json.loads(reply.read())
        except urllib.error.HTTPError as error:
            if error.code != 409:
                raise EnvError(f"Transmission refused {method}: HTTP {error.code}") from error
            session = error.headers.get("X-Transmission-Session-Id") or ""  # the first answer gives the id
            continue
        except (OSError, ValueError):
            time.sleep(2)  # the server still starts
            continue
        if answer.get("result") != "success":
            raise EnvError(f"Transmission refused {method}: {answer.get('result')}")
        return answer["arguments"]
    raise EnvError(f"Transmission did not answer {method}")


def add(ctx: SiteContext, name: str, paused: bool, wanted: int) -> None:
    ask(ctx, "torrent-add", {"metainfo": torrent_file(name), "paused": paused})
    for _ in range(45):
        states = {t["name"]: t["status"] for t in ask(ctx, "torrent-get", {"fields": ["name", "status"]})["torrents"]}
        if states.get(name) == wanted:
            return
        time.sleep(1)
    raise EnvError(f"the torrent {name} has the state {states.get(name)}, not {wanted}")


def make_account(ctx: SiteContext) -> str:
    if ask(ctx, "torrent-get", {"fields": ["id"]})["torrents"]:
        raise EnvError(f"the server already has a torrent; ./servers.sh reset {ctx.name} starts it from nothing")
    ask(ctx, "session-set", QUEUE)
    stored = ask(ctx, "session-get", {})
    if any(stored.get(key) != value for key, value in QUEUE.items()):
        raise EnvError("Transmission did not keep the settings of the queue")
    add(ctx, "parity-active", False, DOWNLOADING)
    add(ctx, "parity-second", True, STOPPED)
    ctx.log("  one torrent may download at a time; parity-active does, parity-second is stopped")
    return "unused-" + secrets.token_hex(8)


SITES["tremotesf-294"] = DockerSite(
    name="tremotesf-294", ready_path="/transmission/web/", first_start_s=180, make_account=make_account,
    sign_in="the address 10.0.2.2 and the port 17730; no user name and no password",
)
