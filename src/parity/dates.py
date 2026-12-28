"""Dates relative to the day of the run, for goals such as "due Friday" or "expiring in 14 days".

A site's TOML files can name them like any placeholder: {today}, {tomorrow}, {yesterday}, {in_14_days}, {3_days_ago}
(written {ago_3_days}) and {monday} to {sunday}, the next such day after today. They are the host's own dates. The
emulator and the browser follow the host's time zone, and a server's container should too (TZ: ${PARITY_TZ:-UTC} in
its compose file), or "today" differs between them in the evening."""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
LIMIT = 60
DATE_NAMES = frozenset({"today", "tomorrow", "yesterday", *WEEKDAYS,
                        *(f"in_{n}_days" for n in range(1, LIMIT + 1)), *(f"ago_{n}_days" for n in range(1, LIMIT + 1))})


def date_values(today: date | None = None) -> dict[str, str]:
    """Every date name with its ISO date."""
    today = today or date.today()
    offsets = {"today": 0, "tomorrow": 1, "yesterday": -1}
    offsets.update({name: (index - today.weekday() - 1) % 7 + 1 for index, name in enumerate(WEEKDAYS)})
    for n in range(1, LIMIT + 1):
        offsets[f"in_{n}_days"], offsets[f"ago_{n}_days"] = n, -n
    return {name: (today + timedelta(days=days)).isoformat() for name, days in offsets.items()}


def dates_used(directory: Path, today: date | None = None) -> dict[str, str]:
    """The dates that a site's TOML files name. A site that names none gets none."""
    text = "".join(path.read_text(encoding="utf-8") for path in sorted(directory.glob("*.toml")))
    values = date_values(today)
    return {name: values[name] for name in sorted(set(re.findall(r"\{([a-z0-9_]+)\}", text)) & DATE_NAMES)}


def mask_dates(data: Any, values: dict[str, Any]) -> Any:
    """`data` with the run's relative dates replaced by their names, so the same starting records made on two days
    compare as equal."""
    dates = {str(value): name for name, value in sorted(values.items(), reverse=True) if name in DATE_NAMES}
    if not dates:
        return data
    text = json.dumps(data, ensure_ascii=False)
    for value, name in dates.items():
        text = text.replace(value, "{" + name + "}")
    return json.loads(text)


def days_of(value: Any) -> set[str]:
    """The calendar days a stored moment can mean: as written, in UTC and in the host's time zone. Apps store a chosen
    day as a date, a local midnight, a UTC midnight, or seconds or milliseconds since 1970."""
    if isinstance(value, bool) or value is None:
        return set()
    try:
        if isinstance(value, (int, float)) or re.fullmatch(r"\d{9,13}", str(value)):
            seconds = float(value)
            moment = datetime.fromtimestamp(seconds / 1000 if seconds > 1e11 else seconds, timezone.utc)
            return {moment.date().isoformat(), moment.astimezone().date().isoformat()}
        text = str(value).strip()
        found = {date.fromisoformat(text[:10]).isoformat()}
        if len(text) > 10:
            moment = datetime.fromisoformat(text)
            if moment.tzinfo is not None:
                found |= {moment.astimezone(timezone.utc).date().isoformat(), moment.astimezone().date().isoformat()}
        return found
    except (ValueError, OverflowError, OSError):
        return set()


def host_timezone(now: datetime | None = None) -> str:
    """A time zone name for a server's container: PARITY_TZ, else the host's present offset from UTC as Etc/GMT+5
    (whole hours only; the sign of these names is reversed by definition), else UTC."""
    chosen = os.environ.get("PARITY_TZ", "").strip()
    if chosen:
        return chosen
    offset = (now or datetime.now().astimezone()).utcoffset() or timedelta()
    hours, rest = divmod(int(offset.total_seconds()), 3600)
    return "UTC" if rest or not hours else f"Etc/GMT{-hours:+d}"
