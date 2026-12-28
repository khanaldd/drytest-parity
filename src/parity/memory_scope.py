"""Screen-level boundaries for the two website-guided Android protocols."""
from __future__ import annotations

import re

_SECRET = re.compile(r"\b(?:pass(?:word|code)|credentials?|api[ -]?key|access[ -]?token|secret|"
                     r"one[ -]?time (?:code|password)|verification code|otp|two.factor|private key|"
                     r"security code|card number|cvv|pin code)\b", re.I)
_AUTH = re.compile(r"^(?:log ?in|sign ?in|authenticate|connect to server|unlock)(?:\b|$)", re.I)


def private_screen(obs):
    """No task memory or local website actions while authenticating or editing a secret."""
    for e in obs.elements:
        if not e.enabled:
            continue
        if _SECRET.search(e.name) and ("type" in e.actions or e.role in ("textbox", "password")):
            return True
        if e.role == "password" or _AUTH.match(e.name.strip()):
            return True
    return any(_AUTH.match(h.strip()) or _SECRET.search(h) for h in obs.headings)
