"""The app files a bug's test installs: which they are, where they come from, and that they are the right ones.

    app_files.py get BUG ...      download what is missing, from the address in the bug's service.toml; checks each file
    app_files.py record BUG ...   write size and SHA-256 of the files on this computer to dataset/app-files.json

A file is fetched again when the server is busy, and an F-Droid file also from three mirrors of F-Droid: twenty
machines that start together are too many for its main server. Only the version with the bug is fetched, with the
helper apps (DAVx5, Nextcloud Files) that the bug needs."""
from __future__ import annotations

import hashlib
import json
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from parity.drivers.android_device import expand_path  # noqa: E402

KNOWN = ROOT / "dataset" / "app-files.json"
MIRRORS = ("https://mirror.fcix.net/fdroid/", "https://plug-mirror.rcac.purdue.edu/fdroid/", "https://ftp.agdsn.de/fdroid/")
ROUNDS = 4


def files_of(bug: str) -> list[tuple[str, str]]:
    """(where to keep it, address) of every app file named in the bug's service.toml."""
    found: dict[str, str] = {}

    def look(part: object) -> None:
        if isinstance(part, dict):
            if isinstance(part.get("apk"), str) and part["apk"]:
                found.setdefault(part["apk"], part.get("apk_url", ""))
            for inner in part.values():
                look(inner)
        elif isinstance(part, list):
            for inner in part:
                look(inner)

    look(tomllib.loads((ROOT / "config" / bug / "service.toml").read_text(encoding="utf-8")).get("android", {}))
    return list(found.items())


def addresses(url: str) -> list[str]:
    main = "https://f-droid.org/"
    return [url] + ([mirror + url[len(main):] for mirror in MIRRORS] if url.startswith((main + "repo/", main + "archive/")) else [])


def facts(data: bytes) -> dict:
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def fetch(url: str, wanted: dict | None) -> bytes:
    said = "no address"
    for turn in range(ROUNDS):
        for address in addresses(url) if url else []:
            try:
                ask = urllib.request.Request(address, headers={"User-Agent": "Mozilla/5.0 (parity app files)"})
                with urllib.request.urlopen(ask, timeout=90) as reply:
                    data = reply.read()
                if not data.startswith(b"PK\x03\x04"):
                    raise ValueError("not an app file")
                if wanted and facts(data) != {key: wanted[key] for key in ("size", "sha256")}:
                    raise ValueError("another file than the one recorded in dataset/app-files.json")
                return data
            except (OSError, ValueError) as exc:
                said = f"{address}: {exc}"
                print(f"  {said}", flush=True)
        time.sleep(10 * (turn + 1))
    raise SystemExit(f"could not be downloaded: {said}")


def main(what: str, bugs: list[str]) -> int:
    known = json.loads(KNOWN.read_text(encoding="utf-8")) if KNOWN.is_file() else {}
    missing = 0
    for bug in bugs:
        for name, url in files_of(bug):
            place, short = expand_path(name), name.partition("parity/apk/")[2] or name.rsplit("/", 1)[-1]
            if what == "record":
                if place.is_file():
                    known[short] = {"url": url, **facts(place.read_bytes())}
                else:
                    missing += 1
                    print(f"{bug}: {short} is not on this computer")
                continue
            wanted = known.get(short)
            if place.is_file() and (not wanted or facts(place.read_bytes()) == {k: wanted[k] for k in ("size", "sha256")}):
                print(f"{bug}: {short} is here")
                continue
            data = fetch(url, wanted)
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_bytes(data)
            print(f"{bug}: {short}, {len(data)} bytes, {'as recorded' if wanted else 'NOT RECORDED: its content is not checked'}")
    if what == "record":
        KNOWN.write_text(json.dumps(dict(sorted(known.items())), indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"{len(known)} files recorded, {missing} missing")
    return 1 if missing else 0


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("get", "record"):
        raise SystemExit(__doc__)
    raise SystemExit(main(sys.argv[1], sys.argv[2:]))
