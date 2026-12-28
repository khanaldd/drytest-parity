"""Account recipe for the capy-983 server (Miniflux 2.2.6): the Google Reader API and one feed with four unread articles.

The image makes the first user from ADMIN_USERNAME / ADMIN_PASSWORD. The app speaks Miniflux's Google Reader API, which has a name
and a password of its own; they are set on the website's integrations page (Miniflux has no API call for it) to the same account.
As in the crawl repository's proof (harness/prove_capy983.py) the feed is in the category Parity. The probes go to adapter.py."""

import base64
import http.cookiejar
import re
import time
import urllib.parse
import urllib.request

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

ARTICLES = ["Parity A", "Parity B", "Parity C", "Parity D"]


def _google_reader(ctx: SiteContext) -> None:
    browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def page(path: str, form: dict[str, str] | None = None) -> str:
        data = urllib.parse.urlencode(form).encode() if form else None
        with browser.open(ctx.base_url.rstrip("/") + path, data, timeout=30) as reply:
            return reply.read().decode("utf-8", "replace")

    def csrf(html: str) -> str:
        found = re.search(r'name="csrf" value="([^"]+)"', html)
        if not found:
            raise EnvError("Miniflux's page has no form to fill")
        return found[1]

    page("/login", {"csrf": csrf(page("/")), "username": ctx.username, "password": ctx.password})
    page("/integration", {"csrf": csrf(page("/integrations")), "googlereader_enabled": "1", "googlereader_username": ctx.username,
                          "googlereader_password": ctx.password})
    if "Auth=" not in page("/accounts/ClientLogin", {"Email": ctx.username, "Passwd": ctx.password}):
        raise EnvError("Miniflux's Google Reader API does not take the test's account")


def make_account(ctx: SiteContext) -> str:
    base, token = ctx.base_url.rstrip("/"), base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    auth = {"Authorization": f"Basic {token}"}
    _google_reader(ctx)
    status, category = ctx.http("POST", base + "/v1/categories", auth, {"title": "Parity"})
    if status != 201:
        raise EnvError(f"Miniflux did not make the category (HTTP {status}); ./servers.sh reset {ctx.name} starts it from nothing")
    status, answer = ctx.http("POST", base + "/v1/feeds", auth, {"feed_url": "http://feed-fixture/parity.xml", "category_id": category["id"]})
    if status != 201:
        raise EnvError(f"Miniflux did not take the feed (HTTP {status}: {str(answer)[:200]})")
    titles: list[str] = []
    deadline = time.monotonic() + 60
    while titles != ARTICLES and time.monotonic() < deadline:
        _, listed = ctx.http("GET", base + "/v1/entries?status=unread&limit=100", auth)
        titles = sorted(item["title"] for item in (listed.get("entries") or [])) if isinstance(listed, dict) else []
        time.sleep(0 if titles == ARTICLES else 1)
    if titles != ARTICLES:
        raise EnvError(f"Miniflux holds {titles} instead of the four unread articles")
    ctx.log(f"  the account '{ctx.username}' has the feed Parity Feed with 4 unread articles; the Google Reader API is on")
    return token


SITES["capy-983"] = DockerSite(
    name="capy-983", ready_path="/healthcheck", first_start_s=180, make_account=make_account,
    sign_in="a Google Reader API (FreshRSS) account: the server http://10.0.2.2:12305, the user name 'tester' and the password",
)
