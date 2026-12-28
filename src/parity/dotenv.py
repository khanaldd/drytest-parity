"""Reading the project's .env file.

Rules, kept deliberately small:
- one KEY=VALUE per line; blank lines and lines starting with # are ignored;
- a leading `export ` is allowed, and a value may be wrapped in single or double quotes;
- a variable already set in the real environment is never overridden;
- an empty value (KEY=) is the same as leaving the line out.
"""

from __future__ import annotations

import os
import re
from collections.abc import MutableMapping
from pathlib import Path

from .errors import ConfigError

_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def parse_env_text(text: str, where: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            raise ConfigError(f"{where}:{number}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if not _KEY.match(key):
            raise ConfigError(f"{where}:{number}: '{key}' is not a valid variable name")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif value[:1] in ("'", '"'):
            raise ConfigError(f"{where}:{number}: the quote around the value of {key} is not closed")
        else:
            comment = value.find(" #")
            if comment != -1:
                value = value[:comment].rstrip()
        values[key] = value
    return values


def load_env_file(path: Path, environ: MutableMapping[str, str] | None = None) -> list[str]:
    """Apply a .env file to the environment. Returns the names that were set from the file."""
    target = os.environ if environ is None else environ
    if not path.is_file():
        return []
    applied: list[str] = []
    for key, value in parse_env_text(path.read_text(encoding="utf-8"), str(path)).items():
        if value == "" or target.get(key, "") != "":
            continue
        target[key] = value
        applied.append(key)
    return applied
