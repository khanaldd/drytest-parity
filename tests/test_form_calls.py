"""[[prepare]] / [[cleanup]] calls with a form-encoded body (`form = { ... }`), for APIs such as qBittorrent's."""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from parity.config import load_config
from parity.errors import ConfigError
from parity.fixtures import run_calls
from parity.state import FormBody, http_json

ROOT = Path(__file__).resolve().parents[1]


def test_the_qbittorrent_site_removes_its_torrent_and_category_with_forms():
    service = load_config(ROOT / "tests" / "data" / "config" / "qbitcontroller-119").service
    assert service.prepare == ()  # blank: the agent adds the torrent itself (2026-12-07)
    delete, remove_category = service.cleanup
    assert delete.form and delete.body == {"hashes": "{seed_hash}", "deleteFiles": "true"}
    assert remove_category.form and remove_category.body == {"categories": "Linux {run_tag}"}


@pytest.mark.parametrize("call, message", [
    ('form = { urls = "x" }\nbody = { urls = "x" }', "not both"),
    ("form = { count = 2 }", "a table of text values"),
    ('form = ["x"]', "a table of text values"),
])
def test_form_mistakes_are_rejected(tmp_path, call, message):
    import shutil

    target = tmp_path / "site"
    shutil.copytree(ROOT / "tests" / "data" / "config" / "qbitcontroller-119", target)
    text = (target / "service.toml").read_bytes().decode("utf-8")
    old = 'form = { hashes = "{seed_hash}", deleteFiles = "true" }'
    assert old in text
    (target / "service.toml").write_bytes(text.replace(old, call).encode("utf-8"))
    with pytest.raises(ConfigError, match=message):
        load_config(target)


def test_a_form_body_is_sent_form_encoded():
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - the name http.server calls
            length = int(self.headers["Content-Length"])
            seen["type"] = self.headers["Content-Type"]
            seen["body"] = self.rfile.read(length).decode("utf-8")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Ok.")

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    try:
        status, _ = http_json("POST", f"http://127.0.0.1:{server.server_port}/add", {},
                              FormBody({"urls": "magnet:?xt=urn:btih:ab&dn=Seed torrent"}))
    finally:
        thread.join(5)
        server.server_close()
    assert status == 200
    assert seen["type"] == "application/x-www-form-urlencoded"
    assert seen["body"] == "urls=magnet%3A%3Fxt%3Durn%3Abtih%3Aab%26dn%3DSeed+torrent"


def test_run_calls_fills_the_form_and_sends_it_as_a_form():
    service = load_config(ROOT / "tests" / "data" / "config" / "qbitcontroller-119").service
    sent = []

    def http(method, url, headers, body):
        sent.append((method, url, body))
        return 200, None

    variables = {"run_tag": "0a1b2c3d", "seed_hash": "0a1b2c3d" * 5}
    run_calls(service.cleanup, base_url="http://x", headers={}, variables=variables, run_tag="0a1b2c3d",
              what="cleanup", log=lambda _line: None, http=http, keep_going=True)
    (method, url, body), (_, _, category) = sent
    assert (method, url) == ("POST", "http://x/api/v2/torrents/delete")
    assert isinstance(body, FormBody) and body["hashes"] == "0a1b2c3d" * 5
    assert isinstance(category, FormBody) and category["categories"] == "Linux 0a1b2c3d"


# ----- probes that read each listed entry's details (Piwigo: the author is only in pwg.images.getInfo) -----

def test_each_listed_entry_is_merged_with_its_details():
    from parity.state import normalize, with_details

    spec = load_config(ROOT / "tests" / "data" / "config" / "piwigo-270").service.probes["photos"]
    listing = {"result": {"images": [{"id": 7, "file": "seed.jpg", "name": "seed"}, {"id": 8, "file": "b.jpg"},
                                     {"id": 9, "file": "c.jpg"}]}}
    asked = []

    def http(method, url, headers):
        asked.append(url)
        if url.endswith("image_id=7"):
            return 200, {"stat": "ok", "result": {"id": 7, "author": "Jane Doe", "categories": [{"name": "Trip 0a1b2c3d"}]}}
        if url.endswith("image_id=9"):
            return 200, {"stat": "ok", "result": {"id": 9, "author": "", "categories": [{"name": "Another album"}]}}
        return 404, None

    merged = with_details(listing, spec, "http://x", {}, "probe photos", http=http)
    assert asked == [f"http://x/ws.php?format=json&method=pwg.images.getInfo&image_id={n}" for n in (7, 8, 9)]
    assert merged[0]["author"] == "Jane Doe" and merged[1]["detail_status"] == 404
    from dataclasses import replace

    # Only this run's photos are kept: those in its album (whose name holds the run's tag).
    kept = normalize(merged, replace(spec, items=""), "0a1b2c3d")
    assert kept == [{"file": "seed.jpg", "name": "seed", "author": "Jane Doe", "categories.0.name": "Trip 0a1b2c3d"}]


def test_details_that_are_a_list_are_kept_whole_under_their_name():
    # Cospend (MoneyBuster, 2026-12-07): a project's bills are a list, read one project at a time.
    from parity.state import normalize, with_details

    spec = load_config(ROOT / "config" / "moneybuster-75").service.probes["projects"]
    listing = [{"id": "trip0a1b2c3d", "name": "Trip 0a1b2c3d", "nb_bills": 1,
                "members": [{"id": 11, "name": "Alice", "color": {"r": 1}}, {"id": 12, "name": "Bob"}]},
               {"id": "other", "name": "Other", "nb_bills": 0, "members": []}]

    def http(method, url, headers):
        if "/projects/trip0a1b2c3d/bills" in url:
            return 200, {"bills": [{"id": 3, "what": "Pizza", "amount": 30, "comment": "", "repeat": "n"}]}
        return 200, {"bills": []}

    merged = with_details(listing, spec, "http://x", {}, "probe projects", http=http)
    assert merged[0]["bills"][0]["what"] == "Pizza" and merged[1]["bills"] == []
    kept = normalize(merged, spec, "0a1b2c3d")
    assert kept == [{"name": "Trip 0a1b2c3d", "members.*.name": ["Alice", "Bob"], "nb_bills": 1,
                     "bills.*.what": ["Pizza"], "bills.*.amount": [30], "bills.*.comment": [""],
                     "bills.*.repeat": ["n"]}]


def test_a_star_in_a_path_takes_the_field_of_every_entry():
    from parity.state import _MISSING, dig

    data = {"members": [{"name": "Alice"}, {"name": "Bob"}, {"id": 3}]}
    assert dig(data, "members.*.name") == ["Alice", "Bob"]  # an entry without the field is left out
    assert dig(data, "members.*") == data["members"]
    assert dig({"members": {"name": "x"}}, "members.*.name") is _MISSING
    assert dig({"members": []}, "members.*.name") == []


@pytest.mark.parametrize("probe, message", [
    ('detail = "pwg.images.getInfo"', "must start with '/'"),
    ('detail = "/ws.php?method=pwg.images.getInfo"', "name a field of the entry"),
    ('detail_at = "result"', "'detail_at' needs 'detail'"),
    ('detail_as = "bills"', "'detail_as' needs 'detail'"),
    ('detail = "/x/{hash}"\ndetail_as = "files"', "'detail_as' = 'files' is never kept"),
])
def test_detail_mistakes_are_rejected(tmp_path, probe, message):
    import shutil

    target = tmp_path / "site"
    shutil.copytree(ROOT / "tests" / "data" / "config" / "qbitcontroller-119", target)
    text = (target / "service.toml").read_bytes().decode("utf-8")
    old = 'path = "/api/v2/torrents/info"'
    assert old in text
    (target / "service.toml").write_bytes(text.replace(old, old + "\n" + probe).encode("utf-8"))
    with pytest.raises(ConfigError, match=message):
        load_config(target)
