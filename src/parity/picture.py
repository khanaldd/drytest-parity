"""A small picture of the screen that goes to the model beside the list of its controls (PARITY_PICTURE=1).

The list leaves out what an app says only by drawing it: that an icon without a name is the X that empties a field, that a
button is greyed out, that two rows are red because they are still required, or that the round button an app calls "Scan"
saves. In the round of 2026-12-31 the agents tried such screens blindly: 29 steps on a sign-in page (paperless-mobile-303),
53 steps in front of a calendar that is one drawn box (etar-2273). Every run of a comparison gets the picture, or none does.

It is taken from the test's own emulator or browser only, never from a real phone, and never while the screen shows a secret.
"""

from __future__ import annotations

import io
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

SIZE = (512, 1024)  # the model is charged by size: about 150 tokens for the coarse look, 600 for the close one


def wanted() -> bool:
    return os.getenv("PARITY_PICTURE") == "1"


def small(shot: bytes) -> bytes:
    """The screenshot as a small JPEG."""
    from PIL import Image

    image = Image.open(io.BytesIO(shot)).convert("RGB")
    image.thumbnail(SIZE)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=70)
    return out.getvalue()


def taker(driver: Any) -> Callable[[], bytes | None] | None:
    """Takes the picture of the driver's screen when it is asked for; None where no picture may be taken."""
    if not wanted() or not getattr(driver, "picture_allowed", lambda: False)():
        return None

    def take() -> bytes | None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "now.png"
            try:
                driver.screenshot(path)
                finish = getattr(driver, "finish_picture", None)
                if finish is not None:
                    finish()
                return small(path.read_bytes())
            except Exception:  # noqa: BLE001 - without a picture the step is decided from the list, as before
                return None

    return take
