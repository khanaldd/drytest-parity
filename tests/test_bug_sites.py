"""Every bug site (config/<slug> with an apk_fixed or a record) that has a record in dataset/<slug>/ must agree
with it. On 2026-12-06 the short-path dataset (dataset/<package id>/) was removed; the sites made for it stay in
config/ and docker/ without a record, and only their ports are still checked."""

import re
from pathlib import Path

import pytest

from parity.config import load_config
from parity.dockersites import SITES, load_recipe_files

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"


def _bug_sites() -> list[str]:
    found = []
    for folder in sorted((ROOT / "config").iterdir()):
        text = (folder / "service.toml").read_text(encoding="utf-8") if (folder / "service.toml").is_file() else ""
        if "apk_fixed" in text or (DATASET / folder.name / "apk-before.txt").is_file():
            found.append(folder.name)
    return found


ALL_BUG_SITES = _bug_sites()
BUG_SITES = [slug for slug in ALL_BUG_SITES if (DATASET / slug / "bug.md").is_file()]


def _norm(text: str) -> str:
    return " ".join(text.split())


def _record_dir(slug: str, package: str) -> Path:
    """dataset/<slug>/: the bug's record (an app may have several bugs there)."""
    return DATASET / slug


def _record(folder: Path, kind: str) -> dict[str, str]:
    text = (folder / f"apk-{kind}.txt").read_text(encoding="utf-8")
    return {
        "file": re.search(r"^File:\s*(\S+)", text, re.M).group(1),
        "url": re.search(r"^URL:\s*(\S+)", text, re.M).group(1),
        "package": re.search(r"^Package:\s*(\S+)", text, re.M).group(1) if "Package:" in text else "",
        "code": (re.search(r"versionCode\s+(\d+)", text) or re.search(r"()$", text)).group(1),
    }


def test_there_is_at_least_one_bug_site():
    assert BUG_SITES, "no config/<slug>/service.toml has an apk_fixed"


@pytest.mark.parametrize("slug", BUG_SITES)
def test_a_bug_site_matches_its_dataset_record(slug):
    config = load_config(ROOT / "config" / slug)
    service = config.service
    package = service.android.package
    assert service.name == slug
    folder = _record_dir(slug, package)
    assert (folder / "bug.md").is_file(), f"no dataset record for {package}"
    # The agents work from the report: without it a site is not ready to run (jtx-1583, 2026-12-24).
    issue = re.search(r"^- Report:\s*(\S+)", (folder / "bug.md").read_text(encoding="utf-8"), re.M).group(1)
    report = folder / "bug-report.txt"
    assert report.is_file() and issue in report.read_text(encoding="utf-8"), f"no bug-report.txt of {issue}"
    before, after = _record(folder, "before"), _record(folder, "after")

    android = service.android
    helper = android.caldav if before["package"] == "at.bitfire.davdroid" != package else None
    if helper:  # the bug is in the app that syncs for the tested one (davx5-3159: DAVx5, seen in Etar)
        assert helper.version_code == int(before["code"])
        assert helper.apk.endswith(before["file"]) and helper.apk_url == before["url"]
        return
    assert android.version_code == int(before["code"])
    assert android.apk.endswith(before["file"]) and android.apk_url == before["url"]
    if android.version_code_fixed or android.apk_fixed:  # the tests run only the version with the bug; not every site names the other
        assert android.version_code_fixed == int(after["code"])
        assert android.apk_fixed.endswith(after["file"]) and android.apk_fixed_url == after["url"]

    bug = (folder / "bug.md").read_text(encoding="utf-8")
    goal = _norm(re.search(r"## Neutral goal[^\n]*\n(.+?)\n\n", bug, re.S).group(1))
    pattern = re.compile("^" + re.sub(r"\\\{\w+\\\}", ".+", re.escape(goal)) + "$")
    goals = [_norm(journey.goal) for journey in config.journeys]
    assert any(pattern.match(candidate) or candidate == goal for candidate in goals), (
        f"no journey has the bug record's neutral goal: {goal!r}; journeys: {goals}")
    # The symptom must not leak into any goal that an agent reads.
    for candidate in goals:
        assert not re.search(r"\b(bug|broken|not saved|check that|verify)\b", candidate, re.I)


@pytest.mark.parametrize("slug", BUG_SITES)
def test_a_bug_site_pins_the_server_version_and_its_port(slug):
    config = load_config(ROOT / "config" / slug)
    service = config.service
    compose = (ROOT / "docker" / slug / "compose.yml").read_text(encoding="utf-8")
    bug = (_record_dir(slug, service.android.package) / "bug.md").read_text(encoding="utf-8")
    version = re.search(r"\d+(?:\.\d+)+", re.search(r"^- Server version:\s*(.+)", bug, re.M).group(1)).group(0)
    assert version in compose, f"compose.yml does not pin the server version {version}"
    assert "latest" not in compose.lower().replace("latest-", ""), "an image tag must not float"
    port = re.search(r":(\d+)$", service.server.web_url).group(1)
    assert f"127.0.0.1:{port}:" in compose, "the published port must be on 127.0.0.1 and match web_url"
    if service.android.reverse_ports:  # the phone's own address, led on to this computer (findroid-406: Android's downloads)
        assert service.android.host == f"127.0.0.1:{port}" and service.android.reverse_ports == (int(port),)
    else:
        assert service.android.host == f"10.0.2.2:{port}"
    assert service.server.api_url.endswith(f":{port}") or service.server.api_url.startswith("http")
    load_recipe_files(ROOT)
    assert slug in SITES, f"docker/{slug}/recipe.py does not register the site"
    assert SITES[slug].name == slug


def test_ports_of_all_bug_sites_are_different():
    ports = {}
    for slug in ALL_BUG_SITES:
        port = re.search(r":(\d+)$", load_config(ROOT / "config" / slug).service.server.web_url).group(1)
        assert port not in ports, f"{slug} and {ports.get(port)} both use port {port}"
        ports[port] = slug
