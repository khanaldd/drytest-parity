"""Putting a finished file in the place of the old one."""

from __future__ import annotations

import time
from pathlib import Path


def swap_in(temporary: Path, path: Path, tries: int = 100, pause_s: float = 0.05) -> None:
    """Replace `path` by `temporary` in one move, so that a crash never leaves a half-written file. Windows refuses the
    move while another program has the old file open, if only to read it (the live page reading run.json ended a
    finished website run with an error, and its memory was lost, 2026-12-22): it is tried again for a few seconds."""
    for attempt in range(tries):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(pause_s)
