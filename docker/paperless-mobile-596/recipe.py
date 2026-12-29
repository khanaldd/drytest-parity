"""Account recipe for the paperless-mobile-596 server (Paperless-ngx 2.20.13): the API token, ISO 8601 dates and one document.

The image makes the account itself. As in the crawl repository's proof (harness/prove_paperlessmobile596.py) one PDF is uploaded over the
API, 'Harbour crane invoice': the report changes the date of a document that is there. It is dated 20 March 2026, so that the change to
the report's date, 26 March, can be seen in the stored data. The website shows dates in ISO 8601, as the report's server does: the
website keeps that choice under settings.date_display.date_locale."""

import json
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

TITLE, CREATED = "Harbour crane invoice", "2026-03-20"
PDF = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
       b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")


def _upload(base: str, headers: dict[str, str]) -> None:
    mark = uuid.uuid4().hex
    body = (f'--{mark}\r\nContent-Disposition: form-data; name="document"; filename="harbour-crane.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n").encode() + PDF + (
            f'\r\n--{mark}\r\nContent-Disposition: form-data; name="title"\r\n\r\n{TITLE}\r\n--{mark}--\r\n').encode()
    request = urllib.request.Request(base + "/documents/post_document/", data=body, method="POST",
                                     headers={**headers, "Content-Type": f"multipart/form-data; boundary={mark}"})
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            json.loads(reply.read())  # the number of the task that files the document
    except urllib.error.HTTPError as error:
        raise EnvError(f"Paperless did not take the document (HTTP {error.code}: {error.read()[:200]!r})") from None
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise EnvError(f"Paperless did not take the document: {error}") from None


def _documents(ctx: SiteContext, base: str, headers: dict[str, str], limit_s: float) -> list[dict[str, Any]]:
    """The stored documents. The first reading loads the search index and can take longer than one request may."""
    status, answer, deadline = 0, None, time.monotonic() + limit_s
    while True:
        try:
            status, answer = ctx.http("GET", base + "/documents/?page_size=100", headers)
        except EnvError as error:
            status, answer = 0, str(error)
        if status == 200 and isinstance(answer, dict):
            return list(answer["results"])
        if time.monotonic() > deadline:
            raise EnvError(f"Paperless did not list its documents (HTTP {status}: {str(answer)[:200]})")
        time.sleep(3)


def make_account(ctx: SiteContext) -> str:
    base, token, status = ctx.base_url.rstrip("/") + "/api", "", 0
    deadline = time.monotonic() + 180
    while not token and time.monotonic() < deadline:
        try:
            status, answer = ctx.http("POST", base + "/token/", None, {"username": ctx.username, "password": ctx.password})
        except EnvError:
            status, answer = 0, None
        token = str(answer.get("token") or "") if status == 200 and isinstance(answer, dict) else ""
        time.sleep(0 if token else 3)
    if not token:
        raise EnvError(f"Paperless gives '{ctx.username}' no API token (HTTP {status}); see: ./servers.sh logs {ctx.name}")
    headers = {"Authorization": f"Token {token}"}
    status, answer = ctx.http("POST", base + "/ui_settings/", headers,
                              {"settings": {"date_display": {"date_locale": "iso-8601"}}})
    if status not in (200, 201):
        raise EnvError(f"Paperless did not take the date format (HTTP {status}: {str(answer)[:200]})")
    found = _documents(ctx, base, headers, 120)
    if not found:
        _upload(base, headers)
        deadline = time.monotonic() + 240
        while not found:  # a worker files it: some seconds, longer right after the first start
            if time.monotonic() > deadline:
                raise EnvError(f"Paperless did not file the document; see: ./servers.sh logs {ctx.name}")
            time.sleep(3)
            found = _documents(ctx, base, headers, 60)
    status, answer = ctx.http("PATCH", f"{base}/documents/{found[0]['id']}/", headers, {"title": TITLE, "created": CREATED})
    if status != 200:
        raise EnvError(f"Paperless did not date the document (HTTP {status}: {str(answer)[:200]})")
    stored = [(entry["title"], str(entry["created"])[:10]) for entry in _documents(ctx, base, headers, 60)]
    if stored != [(TITLE, CREATED)]:
        raise EnvError(f"Paperless does not start with the one document of {CREATED}: {stored}; "
                       f"./servers.sh reset {ctx.name} starts it from nothing")
    ctx.log(f"  made the API token and one document, '{TITLE}' of {CREATED}")
    return token


SITES["paperless-mobile-596"] = DockerSite(
    name="paperless-mobile-596", ready_path="/accounts/login/", first_start_s=600, make_account=make_account,
    sign_in="the server address http://10.0.2.2:17430, the user name 'tester' and the password",
)
