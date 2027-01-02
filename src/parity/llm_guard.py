"""The request-id check, for any LLM client (PARITY_LLM_REQUEST_ID=on).

Each request carries a random id, and the reply must repeat it in a `request_id`
field. Chat bridges that read the answer from a web page (muse-harness, for
example) can return the answer to an earlier request; such a reply is asked for
again, and is never passed on as a decision. When the service keeps answering
other requests, the step fails as an environment error, so the journey ends as
inconclusive, never as a difference in the app.
"""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Callable
from typing import Any

from .errors import EnvError
from .policy import LLMClient, _json_object_text

REQUEST_ID_FIELD = "request_id"
STALE_RETRIES = 4  # extra requests when a reply does not repeat this request's id, or is not JSON at all


def with_request_id(schema: dict[str, Any]) -> dict[str, Any]:
    """The decision schema plus the field that must repeat the request's id."""
    widened = dict(schema)
    widened["properties"] = {**schema["properties"], REQUEST_ID_FIELD: {"type": "string"}}
    widened["required"] = [*schema.get("required", []), REQUEST_ID_FIELD]
    return widened


class RequestIdGuard:
    """Wraps an LLM client; works the same for Claude and for OpenAI-style services."""

    def __init__(
        self,
        inner: LLMClient,
        provider: str,
        *,
        new_id: Callable[[], str] = lambda: secrets.token_hex(4),
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._inner = inner
        self._provider = provider
        self._new_id = new_id
        self._sleep = sleep
        self._stale = 0
        self._non_json = 0
        self.name = inner.name

    def preflight(self) -> None:
        self._inner.preflight()

    @property
    def supports_image_input(self) -> bool:
        return bool(getattr(self._inner, "supports_image_input", False))

    @property
    def supports_picture(self) -> bool:
        return bool(getattr(self._inner, "supports_picture", False))

    @property
    def supports_effort(self) -> bool:
        return bool(getattr(self._inner, "supports_effort", False))

    def decide(self, system: str, user: str, schema: dict[str, Any], *, image: bytes | None = None, detail: str = "",
               effort: str = "") -> str:
        widened = with_request_id(schema)
        echoed: Any = None
        request_id = ""
        stamped = ""
        for attempt in range(1 + STALE_RETRIES):
            if attempt == 0 or not stamped:
                request_id = self._new_id()
                stamped = (f"{user}\n\nREQUEST ID: {request_id}\n"
                           f"Copy this id into your reply as the field \"{REQUEST_ID_FIELD}\".")
            extra = {} if image is None else {"image": image, **({"detail": detail} if detail else {})}
            if effort:
                extra["effort"] = effort
            content = self._inner.decide(system, stamped, widened, **extra)
            try:
                data = json.loads(content if "plan_json" in schema.get("properties", {}) else _json_object_text(content))
            except ValueError:
                if "plan_json" in schema.get("properties", {}):
                    raise
                data = None  # not JSON at all: handled below, like a stale reply
            if not isinstance(data, dict):
                # An empty or prose reply used to go straight back to the policy, which resent the same
                # prompt to the same stuck session (transdroid-618, all arms at step 1, 2026-12-30). Ask
                # again inside the guard with a fresh request id: that is the one thing that can move a
                # chat bridge session. After the retries the last reply still goes back, so the policy
                # can log its head and change its prompt.
                self._non_json += 1
                if attempt < STALE_RETRIES:
                    self._sleep(1.0)
                    stamped = ""  # a new request id on the next try
                    continue
                return content
            echoed = data.pop(REQUEST_ID_FIELD, None)
            if echoed == request_id:
                return json.dumps(data, ensure_ascii=False)
            self._stale += 1
            if attempt < STALE_RETRIES:
                self._sleep(1.0)
        raise EnvError(
            f"'{self._provider}' answered {1 + STALE_RETRIES} times without this request's id "
            f"(it may be returning replies to earlier requests); last id seen: {echoed!r}. "
            "If the model never repeats ids, set PARITY_LLM_REQUEST_ID=off"
        )

    def usage(self) -> dict[str, int]:
        return {**self._inner.usage(), "stale_replies": self._stale, "non_json_replies": self._non_json}

    @property
    def structured_mode(self) -> str | None:
        return getattr(self._inner, "structured_mode", None)

    @property
    def chat_url(self) -> str | None:
        return getattr(self._inner, "chat_url", None)

    @property
    def session_notes(self) -> list[str]:
        return list(getattr(self._inner, "session_notes", []))
