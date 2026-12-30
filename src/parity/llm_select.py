"""Choosing the LLM.

The [llm] table in service.toml gives the defaults. Environment variables,
usually set in the project's .env file, override them:

  PARITY_LLM_PROVIDER     claude | openai | ollama | groq | openrouter | gemini | compatible
  PARITY_LLM_MODEL        the model name, as the provider spells it
  PARITY_LLM_BASE_URL     the API address (required for `compatible`; optional otherwise)
  PARITY_LLM_STRUCTURED   json_schema | json_object | none
  PARITY_LLM_TEMPERATURE  a number from 0 to 2 (not used with claude)
  PARITY_LLM_REASONING    none | low | medium | high: sent as `reasoning_effort`
                          (not used with claude). `none` turns thinking off on
                          Ollama, which maps it to think=false.
  PARITY_LLM_SIDECHAT     on: muse-harness opens a new Muse side chat for every journey
  PARITY_LLM_HEADERS      extra HTTP headers, `name=value` pairs separated by `;`,
                          sent with every request, for every provider
  PARITY_LLM_REQUEST_ID   on | off (default off; any provider). Each request
                          carries a random id that the reply must repeat. A reply
                          without it answers an earlier request (some chat bridges
                          can return a stale reply) and is asked for again.
  PARITY_LLM_EFFORT       low | medium | high | xhigh | max (claude only)
  PARITY_LLM_MAX_TOKENS   reply size limit (claude only)

Every provider except `claude` is reached through the OpenAI-style chat API,
which is what OpenAI itself, local servers and most free services speak.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .config import LLM_PROVIDERS, LlmConfig
from .errors import ConfigError
from .policy import LLMClient

EFFORTS = ("low", "medium", "high", "xhigh", "max")
STRUCTURED_MODES = ("json_schema", "json_object", "none")
REASONING_EFFORTS = ("none", "low", "medium", "high")
_HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]+$")  # an HTTP header name (RFC 9110 token)
# Headers the client sets itself; overriding them would break or leak the request.
_RESERVED_HEADERS = {"authorization", "content-type", "content-length", "host", "user-agent"}


@dataclass(frozen=True)
class Preset:
    kind: str  # which client class talks to it: "claude" or "openai"
    base_url: str
    key_env: str  # the environment variable holding the API key ("" = no key)
    key_required: bool


PRESETS: dict[str, Preset] = {
    # Claude also works without a key in the environment, through an `ant auth login` profile.
    "claude": Preset("claude", "", "ANTHROPIC_API_KEY", False),
    "openai": Preset("openai", "", "OPENAI_API_KEY", True),
    # A model running on this machine, or reached through an SSH tunnel. Free; quality
    # depends on the model. 127.0.0.1, not localhost: on Windows, localhost tries IPv6
    # first and waits about 2 s per request when the server listens on IPv4 only.
    "ollama": Preset("openai", "http://127.0.0.1:11434/v1", "", False),
    # Hosted services with OpenAI-style APIs. Each has had a free tier; check its current terms.
    "groq": Preset("openai", "https://api.groq.com/openai/v1", "GROQ_API_KEY", True),
    "openrouter": Preset("openai", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", True),
    "gemini": Preset("openai", "https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY", True),
    # Anything else that speaks the OpenAI-style chat API. Set PARITY_LLM_BASE_URL.
    "compatible": Preset("openai", "", "PARITY_LLM_API_KEY", False),
}
assert set(PRESETS) == set(LLM_PROVIDERS), "config.LLM_PROVIDERS and PRESETS must list the same providers"


@dataclass(frozen=True)
class LlmSettings:
    provider: str
    kind: str
    model: str
    base_url: str
    key_env: str
    key_required: bool
    effort: str
    max_tokens: int
    refusal_fallback: bool
    structured: str
    temperature: float | None
    reasoning: str | None = None  # OpenAI-style `reasoning_effort`; None = not sent
    headers: dict[str, str] = field(default_factory=dict)  # extra HTTP headers for every request
    request_id: bool = False  # require each reply to repeat its request's random id
    sidechat: bool = False  # muse-harness: every journey gets its own Muse side chat (llm_openai.py)
    # Only with sidechat: after the chat's first reply, the full instructions are not sent again, only a short line
    # (the chat already holds them): about 1,200 tokens less on every step.
    compact_repeat: bool = False

    def key_present(self, env: Mapping[str, str]) -> bool:
        return bool(self.key_env and env.get(self.key_env))

    def describe(self) -> str:
        where = f" at {self.base_url}" if self.base_url else ""
        reasoning = f", reasoning {self.reasoning}" if self.reasoning else ""
        headers = f", headers {', '.join(sorted(self.headers))}" if self.headers else ""
        request_id = ", request ids checked" if self.request_id else ""
        sidechat = ", one Muse side chat per tested app" if self.sidechat else ""
        compact = ", short instructions after the first step" if self.compact_repeat else ""
        return f"{self.provider}: {self.model}{where}{reasoning}{headers}{request_id}{sidechat}{compact}"


def parse_headers(raw: str) -> dict[str, str]:
    """`name=value; name2=value2` into a dict. Strict: a malformed entry is an error."""
    headers: dict[str, str] = {}
    for entry in raw.split(";"):
        entry = entry.strip()
        if not entry:
            continue
        name, sep, value = entry.partition("=")
        name, value = name.strip(), value.strip()
        if not sep or not name or not value:
            raise ConfigError(f"PARITY_LLM_HEADERS: '{entry}' must look like name=value")
        if not _HEADER_NAME.match(name):
            raise ConfigError(f"PARITY_LLM_HEADERS: '{name}' is not a valid header name")
        if name.lower() in _RESERVED_HEADERS:
            raise ConfigError(f"PARITY_LLM_HEADERS: '{name}' is set by the client and cannot be overridden")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ConfigError(f"PARITY_LLM_HEADERS: the value of '{name}' contains a control character")
        if name.lower() in {key.lower() for key in headers}:
            raise ConfigError(f"PARITY_LLM_HEADERS: '{name}' is given twice")
        headers[name] = value
    return headers


def _from_env(env: Mapping[str, str], name: str) -> str | None:
    value = env.get(name, "").strip()
    return value or None


def resolve_llm(cfg: LlmConfig, env: Mapping[str, str]) -> LlmSettings:
    """Combine service.toml and the environment into the settings actually used."""
    provider = _from_env(env, "PARITY_LLM_PROVIDER") or cfg.provider
    if provider not in PRESETS:
        raise ConfigError(f"LLM provider '{provider}' is unknown; choose one of: {', '.join(PRESETS)}")
    preset = PRESETS[provider]
    same_provider = provider == cfg.provider  # only then do the file's model and address apply

    model = _from_env(env, "PARITY_LLM_MODEL") or (cfg.model if same_provider else None)
    if not model:
        raise ConfigError(
            f"PARITY_LLM_MODEL must be set: the provider is '{provider}', "
            f"but service.toml only names a model for '{cfg.provider}'"
        )

    base_url = _from_env(env, "PARITY_LLM_BASE_URL") or (cfg.base_url if same_provider else "") or preset.base_url
    if preset.kind == "claude":
        if base_url:
            raise ConfigError("a base URL is not used with provider 'claude'; remove PARITY_LLM_BASE_URL")
    elif provider == "compatible" and not base_url:
        raise ConfigError("provider 'compatible' needs PARITY_LLM_BASE_URL, for example http://127.0.0.1:1234/v1")
    if base_url and not base_url.startswith(("http://", "https://")):
        raise ConfigError(f"the LLM base URL must start with http:// or https://, got '{base_url}'")

    effort = _from_env(env, "PARITY_LLM_EFFORT") or cfg.effort
    if effort not in EFFORTS:
        raise ConfigError(f"LLM effort '{effort}' is unknown; choose one of: {', '.join(EFFORTS)}")

    structured = _from_env(env, "PARITY_LLM_STRUCTURED") or cfg.structured
    if structured not in STRUCTURED_MODES:
        raise ConfigError(f"PARITY_LLM_STRUCTURED '{structured}' is unknown; choose one of: {', '.join(STRUCTURED_MODES)}")

    max_tokens = cfg.max_tokens
    raw_tokens = _from_env(env, "PARITY_LLM_MAX_TOKENS")
    if raw_tokens is not None:
        if not raw_tokens.isdigit() or int(raw_tokens) < 1:
            raise ConfigError(f"PARITY_LLM_MAX_TOKENS must be a positive whole number, got '{raw_tokens}'")
        max_tokens = int(raw_tokens)

    temperature: float | None = None
    raw_temperature = _from_env(env, "PARITY_LLM_TEMPERATURE")
    if raw_temperature is not None:
        try:
            temperature = float(raw_temperature)
        except ValueError:
            temperature = -1.0
        if not 0.0 <= temperature <= 2.0:
            raise ConfigError(f"PARITY_LLM_TEMPERATURE must be a number from 0 to 2, got '{raw_temperature}'")
        if preset.kind == "claude":
            raise ConfigError("PARITY_LLM_TEMPERATURE is not used with provider 'claude'; remove it")

    reasoning = _from_env(env, "PARITY_LLM_REASONING")
    if reasoning is not None:
        if reasoning not in REASONING_EFFORTS:
            raise ConfigError(
                f"PARITY_LLM_REASONING '{reasoning}' is unknown; choose one of: {', '.join(REASONING_EFFORTS)}"
            )
        if preset.kind == "claude":
            raise ConfigError("PARITY_LLM_REASONING is not used with provider 'claude' (use PARITY_LLM_EFFORT); remove it")

    raw_headers = _from_env(env, "PARITY_LLM_HEADERS")
    headers = parse_headers(raw_headers) if raw_headers is not None else {}

    raw_request_id = _from_env(env, "PARITY_LLM_REQUEST_ID")
    if raw_request_id is not None and raw_request_id not in ("on", "off"):
        raise ConfigError(f"PARITY_LLM_REQUEST_ID must be 'on' or 'off', got '{raw_request_id}'")
    request_id = raw_request_id == "on"

    raw_sidechat = _from_env(env, "PARITY_LLM_SIDECHAT")
    if raw_sidechat is not None and raw_sidechat not in ("on", "off"):
        raise ConfigError(f"PARITY_LLM_SIDECHAT must be 'on' or 'off', got '{raw_sidechat}'")
    sidechat = raw_sidechat == "on"
    if sidechat and (preset.kind == "claude" or not base_url):
        raise ConfigError("PARITY_LLM_SIDECHAT is for muse-harness: use provider 'compatible' with "
                          "PARITY_LLM_BASE_URL=http://127.0.0.1:8787/v1")

    raw_compact = _from_env(env, "PARITY_LLM_COMPACT_REPEAT")
    if raw_compact is not None and raw_compact not in ("on", "off"):
        raise ConfigError(f"PARITY_LLM_COMPACT_REPEAT must be 'on' or 'off', got '{raw_compact}'")
    compact_repeat = raw_compact == "on"
    if compact_repeat and not sidechat:
        raise ConfigError("PARITY_LLM_COMPACT_REPEAT needs PARITY_LLM_SIDECHAT=on: only a chat that keeps the earlier "
                          "messages already holds the instructions")

    return LlmSettings(
        provider=provider, kind=preset.kind, model=model, base_url=base_url, key_env=preset.key_env,
        key_required=preset.key_required, effort=effort, max_tokens=max_tokens,
        # Haiku has no fallback model, and another model must never decide a step of a comparison unseen.
        refusal_fallback=cfg.refusal_fallback and "haiku" not in model, structured=structured, temperature=temperature,
        reasoning=reasoning, headers=headers, request_id=request_id, sidechat=sidechat,
        compact_repeat=compact_repeat,
    )


def build_client(settings: LlmSettings, env: Mapping[str, str], chat: Any = None) -> LLMClient:
    """Create the client for the chosen provider. Each SDK is imported only when it is used.

    `chat` (llm_openai.MuseChat) is the run's shared Muse side chat; None gives the client its own.
    """
    if settings.key_required and not settings.key_present(env):
        raise ConfigError(
            f"provider '{settings.provider}' needs an API key: add {settings.key_env}=... to the .env file"
        )
    client: LLMClient
    if settings.kind == "claude":
        from .llm import ClaudeClient

        client = ClaudeClient(settings)
    else:
        from .llm_openai import OpenAIStyleClient

        client = OpenAIStyleClient(settings, env.get(settings.key_env, "") if settings.key_env else "", chat)
    if settings.request_id:
        from .llm_guard import RequestIdGuard

        client = RequestIdGuard(client, settings.provider)
    return client
