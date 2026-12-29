"""Account recipe for the piwigo-166 server (Piwigo 13.3.0): the account and one album with a photo.

As in the crawl repository's proof (harness/prove_piwigo166.py) Piwigo's installer is filled in and the album 'Parity Album' is made over
the API. The app does not show an album without a photo, so the album holds one. That photo carries a date and a place of its own, and
the recipe looks that Piwigo has read them: the server does what the report says of the web version. The agents upload their own photo.
The probes go to the adapter, which signs in by itself; the 'token' is only a stand-in for the tool, which asks for one."""

import http.cookiejar
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER, EMAIL = "http://127.0.0.1:17950", "tester@example.com"
DB_PASSWORD = "piwigo-166-local-test"  # the same as MYSQL_PASSWORD in compose.yml
ALBUM, SEED = "Parity Album", "Seed photo"
TAKEN, LATITUDE = "2022-09-03 10:20:30", "48.25"  # in the EXIF data of seed-photo.jpg


class _Piwigo:
    """Piwigo's own API and its installer, with a session of their own (urllib, because the tool's calls keep no cookies)."""

    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def post(self, path: str, body: bytes, kind: str = "application/x-www-form-urlencoded") -> bytes:
        request = urllib.request.Request(self.base + path, data=body, headers={"Content-Type": kind})
        try:
            with self.opener.open(request, timeout=120) as reply:
                return bytes(reply.read())
        except urllib.error.HTTPError as error:
            return bytes(error.read())
        except (urllib.error.URLError, OSError) as error:
            raise EnvError(f"Piwigo did not answer: {error}") from None

    def ask(self, method: str, **fields: Any) -> Any:
        raw = self.post("/ws.php?format=json", urllib.parse.urlencode({"method": method, **fields}).encode())
        return self._result(method, raw)

    def upload(self, album: int, name: str, filename: str, photo: bytes) -> None:
        mark, body = uuid.uuid4().hex, b""
        for field, value in (("method", "pwg.images.addSimple"), ("category[]", str(album)), ("name", name)):
            body += f'--{mark}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode()
        body += (f'--{mark}\r\nContent-Disposition: form-data; name="image"; filename="{filename}"\r\n'
                 "Content-Type: image/jpeg\r\n\r\n").encode() + photo + f"\r\n--{mark}--\r\n".encode()
        self._result("pwg.images.addSimple", self.post("/ws.php?format=json", body, f"multipart/form-data; boundary={mark}"))

    @staticmethod
    def _result(method: str, raw: bytes) -> Any:
        try:
            answer = json.loads(raw)
        except ValueError:
            raise EnvError(f"Piwigo answered {method} with no JSON: it is not installed yet") from None
        if not isinstance(answer, dict) or answer.get("stat") != "ok":
            raise EnvError(f"Piwigo did not do {method}: {str(answer)[:200]}")
        return answer.get("result")


def _install(ctx: SiteContext, piwigo: _Piwigo) -> None:
    """The website's first page, filled in: it makes the tables and the first account, the webmaster. Until it is sent, every other
    page and the API lead to it. Tried again while the database is still starting."""
    deadline = time.monotonic() + 300
    while True:
        try:
            piwigo.ask("pwg.session.login", username=ctx.username, password=ctx.password)
            return
        except EnvError as error:
            refused = str(error)
        if time.monotonic() > deadline:
            raise EnvError(f"Piwigo did not sign '{ctx.username}' in: {refused}; see: ./servers.sh logs {ctx.name}")
        if "not installed" in refused:
            try:
                piwigo.post("/install.php?language=en_UK", urllib.parse.urlencode({
                    "language": "en_UK", "dbhost": "db", "dbuser": "piwigo", "dbpasswd": DB_PASSWORD, "dbname": "piwigo",
                    "prefix": "piwigo_", "admin_name": ctx.username, "admin_pass1": ctx.password, "admin_pass2": ctx.password,
                    "admin_mail": EMAIL, "install": "Start installation"}).encode())
            except EnvError as error:
                ctx.log(f"  {error}; trying again")
        time.sleep(5)


def make_account(ctx: SiteContext) -> str:
    piwigo = _Piwigo(ctx.base_url)
    _install(ctx, piwigo)
    albums = {album["name"]: int(album["id"]) for album in piwigo.ask("pwg.categories.getList")["categories"]}
    if ALBUM not in albums:
        albums[ALBUM] = int(piwigo.ask("pwg.categories.add", name=ALBUM, status="public")["id"])
    ctx.wait_for(ADAPTER + "/health", 60)
    status, photos = ctx.http("GET", ADAPTER + "/photos", {})
    if status == 200 and photos == []:
        piwigo.upload(albums[ALBUM], SEED, "seed-photo.jpg", (Path(__file__).parent / "seed-photo.jpg").read_bytes())
        status, photos = ctx.http("GET", ADAPTER + "/photos", {})
    stored = [(photo["name"], photo["albums"], photo["date_creation"]) for photo in photos] if status == 200 else str(photos)[:200]
    if stored != [(SEED, [ALBUM], TAKEN)] or not photos[0]["latitude"].startswith(LATITUDE):
        raise EnvError(f"Piwigo does not start with the one photo and its date and place (HTTP {status}): {stored}; "
                       f"./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  made the account '{ctx.username}' and the album '{ALBUM}' with one photo, whose date and place Piwigo has read")
    return "unused-" + secrets.token_hex(8)


SITES["piwigo-166"] = DockerSite(
    name="piwigo-166", ready_path="/", first_start_s=420, make_account=make_account,
    sign_in="http:// (not https://) and the server 10.0.2.2:17450, the user name 'tester' and the password",
)
