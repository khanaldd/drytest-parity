"""The Claude client behind the LLMClient interface.

The anthropic package is imported only when this client is built, so every
other part of the tool (scripted runs, tests, reports) works without it.
Credentials are resolved by the SDK: ANTHROPIC_API_KEY, or an `ant auth login`
profile. No key is ever read from, or written to, the config files.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar

from .errors import ConfigError, PolicyError

if TYPE_CHECKING:
    from .llm_select import LlmSettings

_FALLBACK_BETA = "server-side-fallback-2026-07-01"
RETRIES = 6  # ten tests at once can meet the rate limit; the SDK keeps the wait that the API asks for
REPLY_SECONDS = 180.0
_NO_CREDENTIALS = "Add ANTHROPIC_API_KEY=... to the .env file, or run `ant auth login`."
T = TypeVar("T")


class ClaudeClient:
    def __init__(self, cfg: LlmSettings) -> None:
        try:
            import anthropic
        except ImportError as exc:
            raise ConfigError("the 'anthropic' package is not installed; run: ./run.sh setup-tools") from exc
        self._anthropic = anthropic
        self._cfg = cfg
        try:
            self._client = anthropic.Anthropic(default_headers=dict(cfg.headers) or None, max_retries=RETRIES, timeout=REPLY_SECONDS)
        except anthropic.CredentialsError as exc:
            # ANTHROPIC_CONFIG_DIR or ANTHROPIC_PROFILE points at a profile that does not exist.
            raise ConfigError(f"no Claude credentials were found. {_NO_CREDENTIALS}") from exc
        self.name = f"claude:{cfg.model}"
        self._usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0}

    def _call(self, request: Callable[[], T]) -> T:
        """Run one SDK call and turn its failures into this tool's two error kinds.

        ConfigError: the user must fix something (credentials, model name).
        PolicyError: this decision failed; the journey ends as policy_error.
        The SDK has already retried rate limits, timeouts and server errors.
        """
        anthropic = self._anthropic
        try:
            return request()
        except anthropic.AuthenticationError as exc:
            raise ConfigError(f"Claude rejected the credentials. {_NO_CREDENTIALS}") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ConfigError(f"these credentials may not use model '{self._cfg.model}': {exc.message}") from exc
        except anthropic.NotFoundError as exc:
            raise ConfigError(f"Claude does not know model '{self._cfg.model}'; check PARITY_LLM_MODEL") from exc
        except anthropic.BadRequestError as exc:
            raise PolicyError(f"Claude rejected the request: {exc.message}") from exc
        except anthropic.RateLimitError as exc:
            raise PolicyError("the Claude rate limit was still exceeded after the SDK's retries") from exc
        except anthropic.APIStatusError as exc:
            raise PolicyError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise PolicyError(f"could not reach the Claude API: {exc}") from exc
        except anthropic.CredentialsError as exc:
            # No key in the environment, and no usable `ant auth login` profile on disk.
            raise ConfigError(f"no Claude credentials were found. {_NO_CREDENTIALS}") from exc
        except TypeError as exc:
            # With no credentials at all, the SDK raises TypeError before sending anything.
            if "authentication" in str(exc).lower():
                raise ConfigError(f"no Claude credentials were found. {_NO_CREDENTIALS}") from exc
            raise

    def preflight(self) -> None:
        """Check the credentials and the model name with one free call, before any journey starts."""
        self._call(lambda: self._client.models.retrieve(self._cfg.model))

    def decide(self, system: str, user: str, schema: dict[str, Any]) -> str:
        request: dict[str, Any] = {
            "model": self._cfg.model,
            "max_tokens": self._cfg.max_tokens,
            # The instructions are the same at every step: kept by the API, they cost a tenth from the second step on.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}],
            # Structured output: the reply is constrained to the decision schema.
            "output_config": {
                "effort": self._cfg.effort,
                "format": {"type": "json_schema", "schema": schema},
            },
        }
        if self._cfg.refusal_fallback:
            # If a safety classifier declines, the API retries on a fallback model
            # inside the same call instead of returning nothing.
            response = self._call(
                lambda: self._client.beta.messages.create(betas=[_FALLBACK_BETA], fallbacks="default", **request)
            )
        else:
            response = self._call(lambda: self._client.messages.create(**request))

        self._usage["calls"] += 1
        # All that was read, kept instructions included, as the other providers count it.
        for kind in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            self._usage["input_tokens"] += int(getattr(response.usage, kind, 0) or 0)
        self._usage["output_tokens"] += int(getattr(response.usage, "output_tokens", 0) or 0)

        if response.stop_reason == "refusal":
            raise PolicyError("Claude declined to answer this step (stop_reason: refusal)")
        if response.stop_reason == "max_tokens":
            raise PolicyError("Claude's reply was cut off; raise PARITY_LLM_MAX_TOKENS")
        for block in response.content:
            if block.type == "text":
                return block.text
        raise PolicyError("Claude's reply contained no text")

    def usage(self) -> dict[str, int]:
        return dict(self._usage)
