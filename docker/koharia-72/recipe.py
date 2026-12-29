"""Account and library recipe for the koharia-72 server (Komga 1.27.1).

As in the dataset repository's proof (harness/prove_koharia72.py): POST /api/v1/claim makes the first account of a fresh server from the
headers X-Komga-Email and X-Komga-Password, and a library over the folder /library holds the series 'Seed series'
with the book 'Seed volume 1' of 6 pages, marked as read: the report starts from a book that has been read.
The pages are pictures drawn here, each with its book's name and its page number. Returns base64(e-mail address:password), which
the tool sends as the Authorization header; Komga takes it for every call."""

import base64
import io
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

SERIES = "Seed series"
BOOKS = {"Seed volume 1": 6}  # the pages of each book
COLOURS = ["#f3ddd3", "#d8e6d0", "#d3dff0", "#f2e8c4", "#e2d6ea", "#d2e8e6"]


def _page(book: str, number: int, pages: int) -> bytes:
    picture = Image.new("RGB", (800, 1200), COLOURS[(number - 1) % len(COLOURS)])
    draw = ImageDraw.Draw(picture)
    middle = (picture.width // 2, picture.height // 2)
    draw.text((middle[0], middle[1] - 60), book, fill="#222222", anchor="mm", font=ImageFont.load_default(size=72))
    draw.text((middle[0], middle[1] + 60), f"page {number} of {pages}", fill="#222222", anchor="mm", font=ImageFont.load_default(size=56))
    data = io.BytesIO()
    picture.save(data, "PNG")
    return data.getvalue()


def write_books(folder: Path) -> Path:
    series = folder / SERIES
    series.mkdir()
    for book, pages in BOOKS.items():
        with zipfile.ZipFile(series / f"{book}.cbz", "w", zipfile.ZIP_STORED) as archive:
            for number in range(1, pages + 1):
                archive.writestr(f"{number:03d}.png", _page(book, number, pages))
    return series


def _ask(ctx: SiteContext, method: str, path: str, headers: dict[str, str], body: Any = None) -> tuple[int, Any]:
    return ctx.http(method, ctx.base_url.rstrip("/") + path, headers, body)


def _listed(ctx: SiteContext, auth: dict[str, str]) -> list[dict[str, Any]]:
    status, answer = _ask(ctx, "GET", "/api/v1/books?size=100", auth)
    return answer["content"] if status == 200 and isinstance(answer, dict) and isinstance(answer.get("content"), list) else []


def make_account(ctx: SiteContext) -> str:
    token = base64.b64encode(f"{ctx.email}:{ctx.password}".encode()).decode()
    auth = {"Authorization": f"Basic {token}"}
    # Without the Authorization header: Komga refuses it for an account that does not exist yet.
    claimed, _ = _ask(ctx, "POST", "/api/v1/claim", {"X-Komga-Email": ctx.email, "X-Komga-Password": ctx.password})
    status, _ = _ask(ctx, "GET", "/api/v2/users/me", auth)
    if status != 200:
        raise EnvError(f"Komga did not make the account (claim HTTP {claimed}, sign-in HTTP {status})")
    with tempfile.TemporaryDirectory() as folder:
        ctx.compose("cp", str(write_books(Path(folder))), "komga:/library")
    status, library = _ask(ctx, "POST", "/api/v1/libraries", auth,
                           {"name": "Seed library", "root": "/library", "scanInterval": "DISABLED", "hashFiles": True})
    if status not in (200, 201) or not isinstance(library, dict):
        raise EnvError(f"Komga did not make the library (HTTP {status}: {str(library)[:200]})")
    rows: list[dict[str, Any]] = []
    for turn in range(90):
        rows = _listed(ctx, auth)
        if {book["name"]: book["media"]["pagesCount"] for book in rows if book["media"]["status"] == "READY"} == BOOKS:
            break
        if turn % 10 == 5:
            _ask(ctx, "POST", f"/api/v1/libraries/{library['id']}/scan", auth)
        time.sleep(2)
    else:
        raise EnvError(f"Komga did not list the books within three minutes: {[(b['name'], b['media']) for b in rows]}"[:500])
    for book in rows:
        status, _ = _ask(ctx, "PATCH", f"/api/v1/books/{book['id']}/read-progress", auth, {"page": BOOKS[book["name"]], "completed": True})
        if status not in (200, 204):
            raise EnvError(f"Komga did not mark '{book['name']}' as read (HTTP {status})")
    stored = {book["name"]: (book.get("readProgress") or {}).get("completed") for book in _listed(ctx, auth)}
    if stored != {name: True for name in BOOKS}:
        raise EnvError(f"the book does not start as read: {stored}")
    ctx.log("  the library is there; its book is marked as read")
    return token


SITES["koharia-72"] = DockerSite(
    name="koharia-72", ready_path="/api/v1/claim", first_start_s=300, make_account=make_account,
    sign_in="the server address http://10.0.2.2:17530, the e-mail address and the password",
)
