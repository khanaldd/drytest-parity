"""scripts/app_files.py (the app files of a bug), and reading drawn words with Tesseract."""
import hashlib
import importlib.util
from pathlib import Path

import pytest

from parity.drivers.read_words import lines_of

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("app_files", ROOT / "scripts" / "app_files.py")
app_files = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app_files)


class Reply:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def __enter__(self) -> "Reply":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def read(self) -> bytes:
        return self.data


def test_the_app_and_its_helper_are_found_but_not_the_repaired_app():
    names = [name for name, _ in app_files.files_of("etar-2019")]
    assert len(names) == 2 and any("davdroid" in name for name in names)
    assert all(url.startswith("https://") for _, url in app_files.files_of("etar-2019"))


def test_a_busy_server_is_followed_by_a_mirror_and_a_wrong_file_is_refused(monkeypatch: pytest.MonkeyPatch):
    good, asked = b"PK\x03\x04right", []

    def answer(ask, timeout):
        asked.append(ask.full_url)
        if len(asked) == 1:
            raise OSError("502")
        return Reply(b"PK\x03\x04wrong" if len(asked) == 2 else good)

    monkeypatch.setattr(app_files.urllib.request, "urlopen", answer)
    wanted = {"size": len(good), "sha256": hashlib.sha256(good).hexdigest()}
    assert app_files.fetch("https://f-droid.org/archive/a.apk", wanted) == good
    assert len({url.split("/")[2] for url in asked}) == 3


def test_a_file_that_never_comes_ends_the_job(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(app_files.time, "sleep", lambda _: None)
    monkeypatch.setattr(app_files.urllib.request, "urlopen", lambda *a, **k: Reply(b"<html>"))
    with pytest.raises(SystemExit, match="not an app file"):
        app_files.fetch("https://example.org/a.apk", None)


def test_the_words_of_one_line_come_together():
    head = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = ["5\t1\t1\t1\t1\t1\t175\t520\t80\t40\t96.1\tStart", "5\t1\t1\t1\t1\t2\t265\t522\t90\t38\t91\tdate*",
            "5\t1\t2\t1\t1\t1\t40\t700\t20\t20\t12\tQ", "4\t1\t2\t1\t1\t0\t0\t0\t9\t9\t-1\t"]
    assert lines_of("\n".join([head, *rows])) == [["Start date*", 175, 520, 355, 560]]
