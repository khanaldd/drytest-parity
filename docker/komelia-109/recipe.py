"""Account and library recipe for the komelia-109 server (Komga 1.23.6).

1. POST /api/v1/claim makes the admin on a fresh server (headers X-Komga-Email, X-Komga-Password; Komga logs in
   with an e-mail address, so the account's e-mail from service.toml is used).
2. POST /api/v2/users/me/api-keys (HTTP Basic) makes an API key; it is sent as "X-API-Key: <key>".
3. The seed library the bug needs: the series 'Seed series' with two short image books 'Seed volume 1' and
   'Seed volume 2' (CBZ files made here with the standard library, solid-colour PNG pages) is copied into the
   container's /library volume and added as a library; the recipe waits until Komga has scanned both books."""

import base64
import struct
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

_PAGES = 4
_COLOURS = [(200, 60, 60), (60, 160, 70), (60, 90, 200), (220, 190, 50)]


def _png(width: int, height: int, colour: tuple[int, int, int]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    row = b"\x00" + bytes(colour) * width
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * height, 9)) + chunk(b"IEND", b""))


def _write_book(path: Path, shift: int) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
        for number in range(_PAGES):
            archive.writestr(f"{number + 1:03d}.png", _png(300, 450, _COLOURS[(number + shift) % len(_COLOURS)]))


def _call(ctx: SiteContext, method: str, path: str, headers: dict[str, str], body=None):
    status, reply = ctx.http(method, ctx.base_url + path, headers, body)
    return status, reply


def _account(ctx: SiteContext) -> str:
    status, _ = _call(ctx, "POST", "/api/v1/claim",
                      {"X-Komga-Email": ctx.email, "X-Komga-Password": ctx.password})
    if status not in (200, 201, 204):
        raise EnvError(f"Komga did not accept the claim (HTTP {status}); is the server already claimed? "
                       "run ./servers.sh reset komelia-109 and start again")
    basic = {"Authorization": "Basic " + base64.b64encode(f"{ctx.email}:{ctx.password}".encode()).decode()}
    status, reply = _call(ctx, "POST", "/api/v2/users/me/api-keys", basic, {"comment": "parity"})
    key = reply.get("key") if isinstance(reply, dict) else None
    if status != 200 or not key:
        raise EnvError(f"Komga did not make an API key (HTTP {status})")
    headers = {"X-API-Key": str(key)}

    with tempfile.TemporaryDirectory() as folder:
        series = Path(folder) / "Seed series"
        series.mkdir()
        _write_book(series / "Seed volume 1.cbz", 0)
        _write_book(series / "Seed volume 2.cbz", 1)
        ctx.compose("cp", str(series), "komga:/library")
    status, _ = _call(ctx, "POST", "/api/v1/libraries", headers, {"name": "Seed library", "root": "/library"})
    if status not in (200, 201):
        raise EnvError(f"Komga did not create the seed library (HTTP {status})")
    for _ in range(60):
        status, reply = _call(ctx, "GET", "/api/v1/books?size=20", headers)
        titles = sorted(b.get("metadata", {}).get("title", "") for b in (reply or {}).get("content", [])) \
            if isinstance(reply, dict) else []
        if titles == ["Seed volume 1", "Seed volume 2"]:
            return str(key)
        time.sleep(2)
    raise EnvError("Komga did not list the two seed books within two minutes")


SITES["komelia-109"] = DockerSite(
    name="komelia-109", ready_path="/api/v1/claim", first_start_s=300, make_account=_account,
    sign_in="the server address, the e-mail address and the password",
)

