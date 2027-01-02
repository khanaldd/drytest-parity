"""Client for OpenAI and for every service that speaks the OpenAI-style chat API.

That covers OpenAI itself, local servers (Ollama, LM Studio) and hosted services
such as Groq, OpenRouter and Gemini's compatibility endpoint. The differences
between them are handled here:

- Not every model supports schema-constrained replies. The client starts with the
  configured mode and, if the service rejects it, steps down once per mode:
  json_schema -> json_object -> none. The decision rules in policy.py apply to
  every reply whichever mode produced it, so a weaker mode costs retries, never
  an unchecked action.
- No token limit, temperature or reasoning effort is sent unless configured,
  because services disagree on those parameters.
"""

from __future__ import annotations

import time
import os
import json
import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar
from urllib.parse import urlsplit

from .errors import ConfigError, EnvError, PolicyError
from .state import http_json

SIDECHAT_ADDRESS_TRIES = 5  # reads of the new side chat's address after the first reply
SIDECHAT_ADDRESS_PAUSE_S = 2.0
REPORT_MUSE_ISOLATION_FAILED = "Muse report isolation failure"

if TYPE_CHECKING:
    from .llm_select import LlmSettings

_MODES = ("json_schema", "json_object", "none")
T = TypeVar("T")


REPEAT_INSTRUCTIONS = ("The same job and rules as in the first message of this chat. Decide the next step for the "
                       "screen below.")


def reply_format_instructions(schema: dict[str, Any]) -> str:
    """Spell out the reply format in words, for models that are not schema-constrained."""
    fields = []
    for name, spec in schema["properties"].items():
        if "enum" in spec:
            kind = "one of " + ", ".join(f'"{value}"' for value in spec["enum"])
        elif spec["type"] == "array" and spec["items"]["type"] == "string":
            kind = "a list of strings, empty when unused"
        elif spec["type"] == "array":
            inner = reply_format_instructions(spec["items"]).partition("exactly these fields: ")[2].rstrip(".")
            kind = f"a list, empty when unused, of objects with exactly these fields: {inner}"
        else:
            kind = {"string": "a string", "integer": "a whole number", "boolean": "true or false"}[spec["type"]]
        fields.append(f'"{name}" ({kind})')
    return (
        "\nReply format: reply with one JSON object and nothing else, with no code fence and no "
        "explanation around it. The object must have exactly these fields: " + "; ".join(fields) + "."
    )


class MuseChat:
    """A Muse session. Isolated experiments retire the chat when a guide or login scope expires."""

    def __init__(self, remember_in: Path | None = None, *, require_fresh: bool = False,
                 report_sessions: Path | None = None) -> None:
        self.url: str | None = None
        self.started = False
        self.require_fresh = require_fresh
        self.account: str | None = None
        self.previous_url: str | None = None
        self.report_sessions = report_sessions
        self.report_session: str | None = None
        self.notes: list[str] = []
        self.scope = None
        self.seen_threads: set[str] = set()
        # With a file (PARITY_MUSE_CHAT_FILE), several commands share one side chat: the first writes its
        # address there, later ones read it and continue in that chat (bug.sh: one chat per tested app).
        self._file = None if require_fresh else remember_in
        if self._file is not None and self._file.is_file():
            saved = self._file.read_text(encoding="utf-8").strip()
            if "/thread/" in saved:
                self.url, self.started = saved, True

    def scope_decision(self, goal: str, signin: str, hints: list[str]) -> None:
        """A shorter next prompt alone would still leave the previous guide in the conversation."""
        if not self.require_fresh:
            return
        task = hashlib.sha256(json.dumps([goal, signin]).encode()).digest()
        advice = hashlib.sha256(json.dumps(hints).encode()).digest() if hints else None
        previous = self.scope
        if previous and self.started and (task != previous[0] or (previous[1] and previous[1] != advice)):
            self.previous_url = self.url
            self.started = False
            self.report_session = self.url = None
        self.scope = (task, advice)

    def remember(self, url: str) -> None:
        if self.require_fresh:
            key = hashlib.sha256(urlsplit(url).path.rstrip("/").encode()).hexdigest()
            if key in self.seen_threads:
                raise EnvError("Muse session isolation failure: previously retired chat")
            self.seen_threads.add(key)
            # One serial campaign may span separate GUI and report subprocesses.
            shared = os.environ.get("PARITY_CAMPAIGN_SESSIONS", "")
            if shared:
                try:
                    with Path(shared).open("a+", encoding="ascii") as ledger:
                        ledger.seek(0)
                        if key in ledger.read().splitlines():
                            raise EnvError("Muse session isolation failure: reused campaign chat")
                        ledger.write(key + "\n")
                except (OSError, UnicodeError) as exc:
                    raise EnvError("Muse session isolation failure: cannot verify campaign chats") from exc
        self.url = url
        if self._file is not None:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_bytes((url + "\n").encode("utf-8"))


REPLY_SECONDS = 120.0  # how long a run waits for one reply of Muse: 9 s at most alone, up to 70 s with ten accounts on one Mac
REPLY_TRIES = 3
API_RETRIES = 6  # of a hosted API: ten tests at once can meet its rate limit, and the wait it asks for is kept (the SDK does)
REPLY_PAUSE_S = 2.0
NOT_READY = "isn't ready"  # the Muse harness, for up to 40 s after one failed reply: it looks at the account again
READY_WAIT_S = 240.0  # so long a request waits for that; 362 of 596 runs were lost without it (2026-12-29)


class OpenAIStyleClient:
    def __init__(self, settings: LlmSettings, api_key: str, chat: MuseChat | None = None) -> None:
        try:
            import openai
        except ImportError as exc:
            raise ConfigError("the 'openai' package is not installed; run: ./run.sh setup-tools") from exc
        self.v2 = os.getenv("PARITY_PILOT_PROTOCOL") == "v2" and os.getenv("PARITY_TASK") == "pilot"
        self.deadline = None
        self._openai = openai
        self._settings = settings
        self._api_key = api_key
        self._chat = chat if chat is not None else MuseChat()
        self._report_isolated = self._chat.report_sessions is not None
        # The runs on GitHub name their account in a header and keep no list of chats. They need the same patience: without it
        # a run was lost after 2 s each time the harness looked at its account (2026-12-29).
        self._patient = not self.v2 and (self._report_isolated or any(k.lower() == "x-muse-account" for k in settings.headers))
        if self.v2 and (not settings.sidechat or settings.compact_repeat or not self._chat.require_fresh):
            raise ConfigError("v2 requires a new isolated side chat and compact repeat off")
        headers = dict(settings.headers)
        if settings.sidechat and self._chat.require_fresh:
            headers = {k: v for k, v in headers.items() if k.lower() not in ("x-muse-thread", "x-muse-chat")}
        # A local server needs no key, but the SDK insists on a non-empty value.
        self._client = openai.OpenAI(
            api_key=api_key or "not-needed",
            base_url=settings.base_url or None,
            timeout=180.0,
            max_retries=0 if self.v2 or self._patient or self._report_isolated else API_RETRIES,
            default_headers=headers or None,
        )
        self.name = f"{settings.provider}:{settings.model}"
        self._mode = settings.structured
        self._usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0}

    def _reply(self, request: dict[str, Any]) -> Any:
        """One reply to one request. In a report run a lost reply is asked for again: replies take 2 to 9 seconds, and
        one that never came ended KitchenOwl's website run after 180 (2026-12-22). So is one the server answered with
        an error of its own (HTTP 5xx: "Muse didn't receive the message ... Try again")."""
        tries = REPLY_TRIES if self._patient else 1
        if tries > 1:
            request = dict(request, timeout=REPLY_SECONDS)
        for number in range(1, tries + 1):
            try:
                return self._call(lambda: self._when_ready(request, READY_WAIT_S if tries > 1 else 0))
            except (PolicyError, self._openai.InternalServerError) as exc:
                failed = isinstance(exc, self._openai.InternalServerError)
                if number == tries or not (failed or isinstance(exc.__cause__, self._openai.APITimeoutError)):
                    if failed:  # the model's server gave up: the run is lost, not wrong (run_long_journeys.py takes another account)
                        raise PolicyError(f"no reply from {self._settings.base_url or 'the OpenAI API'}: HTTP {exc.status_code}: "
                                          f"{str(exc.message)[:200]}") from exc
                    raise
                self._usage["lost_replies"] = self._usage.get("lost_replies", 0) + 1
                if failed:
                    time.sleep(REPLY_PAUSE_S)
        raise AssertionError("unreachable")

    def _when_ready(self, request: dict[str, Any], wait_s: float) -> Any:
        """The reply, asked for again while the harness is looking at the account. The request did not reach the model yet."""
        start = time.monotonic()
        while True:
            try:
                return self._client.chat.completions.create(**request)
            except self._openai.InternalServerError as exc:
                waited = time.monotonic() - start
                if exc.status_code != 503 or NOT_READY not in str(exc) or waited >= wait_s:
                    raise
                time.sleep(REPLY_PAUSE_S)
                self._usage["waited_for_account_s"] = round(self._usage.get("waited_for_account_s", 0) + REPLY_PAUSE_S, 1)

    def _call(self, request: Callable[[], T]) -> T:
        """Run one SDK call. ConfigError = the user must fix something; PolicyError = this call failed."""
        openai = self._openai
        settings = self._settings
        try:
            return request()
        except openai.AuthenticationError as exc:
            hint = f"check {settings.key_env} in the .env file" if settings.key_env else "check the server's settings"
            raise ConfigError(f"'{settings.provider}' rejected the API key; {hint}") from exc
        except openai.PermissionDeniedError as exc:
            raise ConfigError(f"this key may not use model '{settings.model}' on '{settings.provider}': {exc.message}") from exc
        except openai.NotFoundError as exc:
            raise ConfigError(
                f"'{settings.provider}' does not know model '{settings.model}' (or the base URL is wrong); "
                "check PARITY_LLM_MODEL and PARITY_LLM_BASE_URL"
            ) from exc
        except openai.RateLimitError as exc:
            raise PolicyError(f"the '{settings.provider}' rate limit or quota was exceeded: {exc.message}") from exc
        except openai.APITimeoutError as exc:
            # A slow reply is a failed call, not a wrong address. It must not stop a whole campaign.
            raise PolicyError(f"no reply from {settings.base_url or 'the OpenAI API'} within the time limit") from exc
        except openai.APIConnectionError as exc:
            where = settings.base_url or "the OpenAI API"
            raise ConfigError(f"could not connect to {where}; is the service running and the address right?") from exc

    def preflight(self) -> None:
        """Check the address and the key before any journey starts.

        Uses the model list, which costs nothing. A service without that endpoint
        is not an error: the first real call will show whether it works.
        """
        openai = self._openai
        try:
            self._call(lambda: self._client.models.list())
        except (ConfigError, PolicyError) as exc:
            if isinstance(exc.__cause__, openai.NotFoundError):
                return
            raise
        except openai.APIStatusError:
            return

    def scope_decision(self, ctx) -> None:
        if self.v2 or self._report_isolated:
            self._chat.scope_decision(ctx.goal, ctx.signin, ctx.hints)

    @property
    def supports_image_input(self) -> bool:
        # Image transport capability does not attest the source screenshot pixels.
        from .android_model_context import APP_CONTENT_IMAGE_TRANSPORT_READY

        return (APP_CONTENT_IMAGE_TRANSPORT_READY and os.getenv("PARITY_OPENAI_IMAGE_INPUT") == "1"
                and not getattr(self, "_image_rejected", False))

    @property
    def supports_picture(self) -> bool:
        """The small picture of a test screen (picture.py); off for good once the service has refused one."""
        return not self._settings.sidechat and not getattr(self, "_image_rejected", False)

    @property
    def supports_effort(self) -> bool:
        """Whether one call can ask for more thinking than the others (`effort`); off for good once the service refused it."""
        return not self.v2 and not self._settings.sidechat and not getattr(self, "_effort_rejected", False)

    def decide(self, system: str, user: str, schema: dict[str, Any], *, image: bytes | None = None, detail: str = "",
               effort: str = "") -> str:
        import base64

        from .android_model_context import MAX_IMAGE_BYTES

        image = image if ((self.supports_picture if detail else self.supports_image_input) and image
                          and len(image) <= MAX_IMAGE_BYTES) else None
        openai = self._openai
        settings = self._settings
        if self._report_isolated and self._chat.started and not self._chat.report_session:
            raise EnvError(f"{REPORT_MUSE_ISOLATION_FAILED}: the stage has no verified chat")
        if settings.sidechat and self._chat.require_fresh and self._chat.previous_url is None:
            try:
                self._prepare_fresh_chat()
            except (ConfigError, EnvError, PolicyError, openai.APIStatusError) as exc:
                if self._report_isolated:
                    raise EnvError(f"{REPORT_MUSE_ISOLATION_FAILED}: could not read the starting chat") from exc
                raise
        # In a Muse side chat that has already answered, the chat holds the instructions: send a short line.
        if settings.compact_repeat and settings.sidechat and self._chat.started:
            system = REPEAT_INSTRUCTIONS
        messages = [
            {"role": "system", "content": system + reply_format_instructions(schema)},
            {"role": "user", "content": user},
        ]
        if image is not None:
            messages[1]["content"] = [
                {"type": "text", "text": user},
                {"type": "image_url", "image_url": {
                    "url": f"data:image/{'png' if image.startswith(bytes([0x89])) else 'jpeg'};base64,"
                           + base64.b64encode(image).decode("ascii"),
                    **({"detail": detail} if detail else {})}},
            ]
        while True:
            request: dict[str, Any] = {"model": settings.model, "messages": messages}
            if settings.temperature is not None:
                request["temperature"] = settings.temperature
            if effort and self.supports_effort:
                request["reasoning_effort"] = effort
            elif settings.reasoning is not None:
                request["reasoning_effort"] = settings.reasoning
            headers = self._chat_headers()
            if headers:
                request["extra_headers"] = headers
            if self._mode == "json_schema":
                request["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "decision", "strict": True, "schema": schema},
                }
            elif self._mode == "json_object":
                request["response_format"] = {"type": "json_object"}
            if self.v2:
                if self.deadline:
                    remaining = self.deadline - time.monotonic()
                    if remaining <= 0:
                        raise PolicyError("v2 deadline")
                    request["timeout"] = min(180.0, remaining)
                self._usage["transport"] = self._usage.get("transport", 0) + 1
                self._usage["unknown_usage"] = self._usage.get("unknown_usage", 0) + 1
                audit = os.getenv("PARITY_REQUEST_LOG")
                if audit:
                    body = {k: v for k, v in request.items() if k not in ("extra_headers", "timeout")}
                    row = dict(sha=hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
                               model=settings.model, mode=self._mode,
                               chars={"system": len(messages[0]["content"]), "user": len(user)},
                               image_bytes=len(image or b""),
                               token_basis="bridge_estimate",
                               trial=os.getenv("PARITY_TRIAL"), attempt=os.getenv("PARITY_ATTEMPT"))
                    with Path(audit).open("a", encoding="utf-8") as stream:
                        stream.write(json.dumps(row) + "\n")
            if image is not None:
                self._usage["image_requests"] = self._usage.get("image_requests", 0) + 1
                self._usage["image_bytes"] = self._usage.get("image_bytes", 0) + len(image)
            try:
                response = self._reply(request)
                break
            except (ConfigError, PolicyError) as exc:
                if image is not None and not detail:
                    raise type(exc)("image transport request failed") from None
                raise
            except openai.BadRequestError as exc:
                if effort and self.supports_effort:
                    self._effort_rejected = True
                    self._usage["effort_fallbacks"] = self._usage.get("effort_fallbacks", 0) + 1
                    continue
                if image is not None:
                    self._image_rejected = True
                    self._usage["image_fallbacks"] = self._usage.get("image_fallbacks", 0) + 1
                    image = None
                    messages[1]["content"] = user
                    continue
                # Usually: this model or service does not support the reply-format mode.
                position = _MODES.index(self._mode)
                if position + 1 < len(_MODES):
                    if self.v2:
                        self._usage["schema_fallbacks"] = self._usage.get("schema_fallbacks", 0) + 1
                    self._mode = _MODES[position + 1]
                    continue
                hint = " (it may not accept PARITY_LLM_REASONING; try removing it)" if settings.reasoning else ""
                raise PolicyError(f"'{settings.provider}' rejected the request{hint}: {exc.message}") from exc
            except openai.APIStatusError as exc:
                if image is not None and not detail:
                    raise PolicyError(f"image request failed (HTTP {exc.status_code})") from None
                raise PolicyError(f"'{settings.provider}' API error {exc.status_code}: {exc.message}") from exc

        self._usage["calls"] += 1
        if effort and self.supports_effort:
            self._usage["thinking_calls"] = self._usage.get("thinking_calls", 0) + 1
        usage = getattr(response, "usage", None)
        self._usage["input_tokens"] += int(getattr(usage, "prompt_tokens", 0) or 0)
        self._usage["output_tokens"] += int(getattr(usage, "completion_tokens", 0) or 0)

        if self.v2:
            if all(getattr(usage, k, None) is not None for k in ("prompt_tokens", "completion_tokens")):
                self._usage["unknown_usage"] -= 1
            if self._chat.started:
                status, data = self._read_chat()
                if status != 200 or not isinstance(data, dict) or not self._chat.url or data.get("threadUrl") != self._chat.url:
                    raise EnvError("v2 session isolation failure: unexpected chat continuation")
        if self._report_isolated:
            self._check_report_session()
        else:
            self._chat_started_ok()
        if not response.choices:
            raise PolicyError(f"'{settings.provider}' returned no reply")
        choice = response.choices[0]
        if getattr(choice.message, "refusal", None):
            raise PolicyError(f"the model declined to answer this step: {choice.message.refusal}")
        if choice.finish_reason == "length":
            raise PolicyError("the model's reply was cut off before it finished")
        if choice.finish_reason == "content_filter":
            raise PolicyError("the model's reply was blocked by a content filter")
        if not choice.message.content:
            raise PolicyError(f"'{settings.provider}' returned an empty reply")
        return choice.message.content

    # ----- Muse side chats -----

    def _check_report_session(self) -> None:
        """Confirm the response belongs to this stage before passing it to the GUI policy."""
        try:
            if self._chat.started:
                status, data = self._read_chat()
                if status != 200 or not isinstance(data, dict) or data.get("threadUrl") != self._chat.url:
                    raise ValueError("unexpected chat continuation")
                return
            self._chat_started_ok()
            chat = urlsplit(self._chat.url or "")
            thread = chat.path.rstrip("/")
            if not chat.netloc or not thread.startswith("/thread/") or thread == "/thread/new":
                raise ValueError("no confirmed chat address")
            fingerprint = hashlib.sha256(thread.encode()).hexdigest()
            ledger = self._chat.report_sessions
            assert ledger is not None
            if ledger.exists() and fingerprint in ledger.read_text(encoding="utf-8").splitlines():
                raise ValueError("chat already used in this campaign")
            with ledger.open("a", encoding="utf-8") as stream:
                stream.write(fingerprint + "\n")
            self._chat.report_session = fingerprint
        except (EnvError, OSError, ValueError, PolicyError) as exc:
            self._chat.report_session = None
            raise EnvError(f"{REPORT_MUSE_ISOLATION_FAILED}: could not verify a distinct stage chat") from exc

    def _chat_headers(self) -> dict[str, str]:
        if not self._settings.sidechat:
            return {}
        route = {"x-muse-account": self._chat.account} if self._chat.account else {}
        if self._chat.url:
            return {**route, "x-muse-chat": self._chat.url}
        if not self._chat.started:
            return {**route, "x-muse-thread": "new"}
        if self._chat.require_fresh:
            raise PolicyError("the pilot has no verified fresh Muse chat")
        return route

    def _read_chat(self) -> tuple[int, Any]:
        root = self._settings.base_url.rstrip("/")
        root = root[: -len("/v1")] if root.endswith("/v1") else root
        headers = {"x-muse-account": self._chat.account} if self._chat.account else None
        return http_json("GET", f"{root}/v1/muse/chat?max=1", headers=headers, timeout=60, bearer_token=self._api_key)

    def _prepare_fresh_chat(self) -> None:
        # The gateway can route a chat request and the address lookup to different accounts.
        account = next((v for k, v in self._settings.headers.items() if k.lower() == "x-muse-account"), "")
        if not account:
            response = self._call(self._client.models.with_raw_response.list)
            account = response.headers.get("x-muse-account", "")
        self._chat.account = account
        try:
            status, data = self._read_chat()
        except EnvError as exc:
            raise PolicyError(f"could not check the Muse chat before starting the pilot: {exc}") from exc
        url = data.get("threadUrl") if isinstance(data, dict) else None
        if status != 200 or not isinstance(url, str):
            raise PolicyError("could not check the Muse chat before starting the pilot")
        self._chat.previous_url = url

    def _chat_started_ok(self) -> None:
        """After the first reply: read the new side chat's address from the harness, to continue in it."""
        if not self._settings.sidechat or self._chat.started:
            return
        self._chat.started = True
        # Muse moves the page to the new side chat's address a moment after the reply; read it again a few
        # times before giving up (2026-12-03: one read came too early and the run lost its chat's address).
        for attempt in range(SIDECHAT_ADDRESS_TRIES):
            try:
                status, data = self._read_chat()
            except EnvError as exc:
                data, status = None, 0
                if attempt == SIDECHAT_ADDRESS_TRIES - 1:
                    self._chat.notes.append(f"could not read the side chat's address: {exc}")
            url = data.get("threadUrl") if isinstance(data, dict) else None
            if (status == 200 and isinstance(url, str) and "/thread/" in url
                    and url != self._chat.previous_url
                    and not ((self.v2 or self._report_isolated) and url.endswith("/thread/new"))):
                self._chat.remember(url)
                return
            if attempt < SIDECHAT_ADDRESS_TRIES - 1:
                time.sleep(SIDECHAT_ADDRESS_PAUSE_S)
        if self._chat.require_fresh:
            raise PolicyError("the pilot could not verify that Muse opened a fresh chat")
        self._chat.notes.append("this run's requests continue the current Muse chat: the harness "
                                "did not give the new side chat's address")

    @property
    def chat_url(self) -> str | None:
        return self._chat.url

    @property
    def session_notes(self) -> list[str]:
        return list(self._chat.notes)

    def usage(self) -> dict[str, int]:
        return dict(self._usage)

    @property
    def structured_mode(self) -> str:
        """The reply-format mode in use after any step-downs."""
        return self._mode
