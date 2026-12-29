"""Start state of the owncloud-1842 server (ownCloud 9.1.1): one small text file, without a public link.

The image makes the account itself. As in the crawl repository's proof (harness/prove_owncloud1842.py) the file parity-share-1842.txt is
put there over WebDAV; sharing it is the task. The probes go to adapter.py, which holds the account itself; the tool wants a token, so it
gets a random word nothing uses."""

import base64
import secrets
import time
import urllib.error
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ADAPTER = "http://127.0.0.1:18120"
FILE = "parity-share-1842.txt"


def make_account(ctx: SiteContext) -> str:
    account = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()

    def dav(method: str, path: str, body: bytes | None = None) -> int:
        request = urllib.request.Request(f"{ctx.base_url.rstrip('/')}/remote.php/webdav/{path}", body,
                                         {"Authorization": f"Basic {account}", "Depth": "0", "Content-Type": "text/plain"}, method=method)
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
    # The welcome window of a new account; when it cannot be turned off, a visitor closes it with its cross.
    told = ctx.run("owncloud", "sh", "-c", "cd /var/www/owncloud && (su -s /bin/sh -c 'php occ app:disable firstrunwizard' www-data"
                                           " || occ app:disable firstrunwizard) 2>&1 || true")
    if "disabled" not in told:
        ctx.log(f"  the welcome window stays on: {told.strip()[-150:]}")
    if (status := dav("PUT", FILE, b"parity share 1842\n")) not in (201, 204):
        raise EnvError(f"ownCloud did not take the file {FILE} (HTTP {status})")
    ctx.wait_for(ADAPTER + "/health", 120)
    status, links = ctx.http("GET", ADAPTER + "/links", {})
    if status != 200 or links != []:
        raise EnvError(f"ownCloud does not start without public links (HTTP {status}: {str(links)[:200]})")
    ctx.log(f"  the file {FILE} is there, without a public link")
    return "unused-" + secrets.token_hex(8)


SITES["owncloud-1842"] = DockerSite(
    name="owncloud-1842", ready_path="/status.php", first_start_s=300, make_account=make_account,
    sign_in="the server address http://10.0.2.2:17620, the user name 'tester' and the password",
)
