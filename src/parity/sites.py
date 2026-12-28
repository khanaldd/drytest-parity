"""Sites: each website the tool can test is one folder, config/<name>/, holding
service.toml (the website, its API, its Android app) and journeys.toml (what to test).

`web.sh gitea` and `app.sh http://127.0.0.1:3000` both find config/gitea: a site is named
by its folder name or by its website address.
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from .config import load_config
from .errors import ConfigError


@dataclass(frozen=True)
class Site:
    name: str
    folder: Path
    web_url: str
    package: str
    hosted: bool
    journeys: tuple[str, ...]

    def describe(self) -> str:
        if not self.hosted:
            kind = "a private test server the tool builds"
        elif host_of(self.web_url) in ("127.0.0.1", "localhost"):
            kind = "a test server in Docker: ./servers.sh up " + self.name
        else:
            kind = "a real website"
        return f"{self.name:<10} {self.web_url:<26} app {self.package:<22} ({kind}; {len(self.journeys)} journeys)"


def host_of(address: str) -> str:
    """'https://www.example.com/x' -> 'example.com'; 'example.com' -> 'example.com'."""
    text = address.strip().lower()
    if "://" not in text:
        text = "https://" + text
    host = urllib.parse.urlsplit(text).hostname or ""
    return host.removeprefix("www.")


def list_sites(config_root: Path) -> tuple[list[Site], list[str]]:
    """Every valid site folder, and a note for each folder whose configuration is broken."""
    sites: list[Site] = []
    problems: list[str] = []
    if not config_root.is_dir():
        return sites, [f"there is no config folder at {config_root}"]
    for folder in sorted(path for path in config_root.iterdir() if (path / "service.toml").is_file()):
        try:
            config = load_config(folder)
        except ConfigError as exc:
            problems.append(f"{folder.name}: {exc}")
            continue
        service = config.service
        sites.append(Site(name=folder.name, folder=folder, web_url=service.server.url,
                          package=service.android.package, hosted=service.server.hosted,
                          journeys=tuple(journey.id for journey in config.journeys)))
    return sites, problems


def find_site(config_root: Path, wanted: str) -> Site:
    """The site named `wanted` (folder name) or living at `wanted` (website address)."""
    sites, problems = list_sites(config_root)
    key = wanted.strip().rstrip("/")
    for site in sites:
        if key.lower() == site.name.lower():
            return site
    host = host_of(key)
    matches = [site for site in sites if host and host_of(site.web_url) == host]
    if len(matches) == 1:
        return matches[0]
    listing = "\n".join(f"  {site.describe()}" for site in sites) or "  (none)"
    broken = "".join(f"\n  not usable: {problem}" for problem in problems)
    raise ConfigError(
        f"no site matches '{wanted}'. Sites that can be tested:\n{listing}{broken}\n"
        "To add a website: copy config/gitea to config/<name>, then change the addresses, the app's "
        "package name, the API checks (probes) and the journeys. dataset/<site>/<site>.txt lists what each site needs."
    )
