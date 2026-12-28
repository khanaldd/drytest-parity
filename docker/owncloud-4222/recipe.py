"""Start state of the owncloud-4222 server (ownCloud 10.13.4): one folder with a file that has no extension.

The image makes the account itself. As in the crawl repository's proof (harness/prove_owncloud4222.py): the folder 'Parity Files
4222' holds the file parity-notes and the empty folder 'Archive 4222'. The welcome window of a new account is turned off. The
probes go to adapter.py, which holds the account itself; the tool wants a token, so it gets a random word nothing uses."""

import base64
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

FOLDER = "Parity Files 4222"


def make_account(ctx: SiteContext) -> str:
    account = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()

    def dav(method: str, path: str, body: bytes | None = None) -> int:
        url = f"{ctx.base_url.rstrip('/')}/remote.php/dav/files/{ctx.username}/{urllib.parse.quote(path)}"
        request = urllib.request.Request(url, body, {"Authorization": f"Basic {account}", "Depth": "0"}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
                return reply.status
        except urllib.error.HTTPError as error:
            return error.code
        except OSError:
            return 0

    deadline = time.monotonic() + 180
    while (status := dav("PROPFIND", "")) != 207:
        if time.monotonic() > deadline:
            raise EnvError(f"ownCloud does not let '{ctx.username}' in (HTTP {status}); see: ./servers.sh logs {ctx.name}")
        time.sleep(2)
    ctx.run("owncloud", "occ", "app:disable", "firstrunwizard")
    made = [dav("MKCOL", FOLDER), dav("MKCOL", f"{FOLDER}/Archive 4222"),
            dav("PUT", f"{FOLDER}/parity-notes", b"parity notes content 4222\n")]
    if made != [201, 201, 201]:
        raise EnvError(f"ownCloud did not make the start files (HTTP {made}); ./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  the folder {FOLDER} holds parity-notes and an empty folder")
    return "unused-" + secrets.token_hex(8)


SITES["owncloud-4222"] = DockerSite(
    name="owncloud-4222", ready_path="/status.php", first_start_s=300, make_account=make_account,
    sign_in="the server address http://10.0.2.2:12304, the user name 'tester' and the password",
)
