"""A goal that names a weekday shows the date the checker expects: on a Sunday, "Sunday" is ambiguous (2026-12-20)."""
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def test_owned_goals_name_the_checked_date_next_to_each_checked_weekday():
    checked = 0
    for site in sorted((ROOT / "tests/data/gui/config").glob("own-*")):
        spec = site / "pilot-v2.toml"
        if not spec.exists():
            continue
        text = re.sub(r"(?m)^\s*#.*$", "", spec.read_text(encoding="utf-8"))
        for journey in tomllib.loads((site / "journeys.toml").read_text(encoding="utf-8")).get("journey", []):
            block = re.search(r"^\[" + re.escape(journey["id"]) + r"\](.*?)(?=^\[|\Z)", text, re.S | re.M)
            used = set(re.findall(r"\{(" + "|".join(DAYS) + r")\}", block[1])) if block else set()
            for day in used:
                checked += 1
                assert re.search(day + r" \(\{" + day + r"\}\)", journey["goal"], re.I), (site.name, journey["id"], day)
    assert checked >= 4
