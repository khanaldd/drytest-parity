"""Values the LLM never sees: the password, the API token, and codes sent by email.

A goal names them with markers such as <<password>> and <<email_code>>. The agent types the
marker itself; just before the step is performed, the executor replaces it with the real
value (loop.run_steps). Prompts, step records, logs and evidence keep the marker, and the
real value is added to the run's redaction list as soon as it is known.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from .errors import ActionError

MARKER = re.compile(r"<<([a-z_]+)>>")


BLANK = "********"
_HEAD = 12  # a long secret is also found by its first characters


def hide_secrets(text: str, secrets: list[str]) -> str:
    """`text` with every secret blanked out, including the shortened start of a long one.

    A screen shows a long value (an access token is about 1000 characters) cut short, so the whole secret
    never appears. For a secret of 24 characters or more, any run of text that starts with its first 12
    characters and goes on matching it is blanked too.
    """
    for secret in sorted((s for s in secrets if s), key=len, reverse=True):
        text = text.replace(secret, BLANK)
    for secret in secrets:
        if len(secret) < 2 * _HEAD:
            continue
        head = secret[:_HEAD]
        start = text.find(head)
        while start != -1:
            end = start + _HEAD
            while end < len(text) and end - start < len(secret) and text[end] == secret[end - start]:
                end += 1
            text = text[:start] + BLANK + text[end:]
            start = text.find(head, start + len(BLANK))
    return text


class SecretValues:
    def __init__(self, providers: dict[str, Callable[[], str]], on_value: Callable[[str], None]) -> None:
        self._providers = providers
        self._on_value = on_value  # adds the value to the redaction list

    def names(self) -> list[str]:
        return sorted(self._providers)

    def fill(self, text: str) -> str:
        """`text` with every marker replaced. An unknown marker fails the step, with the reason."""

        def substitute(match: re.Match[str]) -> str:
            name = match.group(1)
            provider = self._providers.get(name)
            if provider is None:
                known = ", ".join(f"<<{n}>>" for n in self.names()) or "none"
                raise ActionError(f"<<{name}>> is not a value this run can supply (available: {known})")
            value = provider()
            if not value:
                raise ActionError(f"<<{name}>> has no value; set it in .env")
            self._on_value(value)
            return value

        return MARKER.sub(substitute, text)
