"""files.swap_in: a finished file takes the place of the old one, also while another program reads the old one."""

import re
from pathlib import Path

import pytest

from parity import files

ROOT = Path(__file__).resolve().parents[1]


def test_a_swap_windows_refuses_is_tried_again(tmp_path, monkeypatch):
    refusals = [PermissionError("access denied")] * 3
    real = Path.replace

    def replace(self, target):
        if refusals:
            raise refusals.pop()
        return real(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(files.time, "sleep", lambda seconds: None)
    old, new = tmp_path / "run.json", tmp_path / "run.json.tmp"
    old.write_text("old")
    new.write_text("new")
    files.swap_in(new, old)
    assert old.read_text() == "new" and not new.exists()

    refusals[:] = [PermissionError("access denied")] * 5
    new.write_text("newer")
    with pytest.raises(PermissionError):
        files.swap_in(new, old, tries=3)
    assert old.read_text() == "new"


def test_every_saved_file_uses_it():
    """A bare replace of a temporary file is the fault that lost a website run (2026-12-22)."""
    for path in (ROOT / "src/parity").rglob("*.py"):
        if path.name != "files.py":
            assert not re.search(r"\btemporary\.replace\(", path.read_text(encoding="utf-8")), path.name


def test_no_nextcloud_server_keeps_its_data_in_sqlite():
    """SQLite takes one writer at a time; two events uploaded together got "database is locked" (2026-12-22)."""
    servers = [path for path in (ROOT / "docker").glob("*/compose.yml") if "image: nextcloud:" in path.read_text(encoding="utf-8")]
    assert servers
    for path in servers:
        text = path.read_text(encoding="utf-8")
        assert "SQLITE_DATABASE" not in text and ("MYSQL_HOST: db" in text or "POSTGRES_HOST: db" in text) and "condition: service_healthy" in text, path.parent.name
