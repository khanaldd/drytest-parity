import pytest

from parity.config import LLM_PROVIDERS, LlmConfig
from parity.dotenv import load_env_file, parse_env_text
from parity.errors import ConfigError
from parity.llm_select import PRESETS, build_client, resolve_llm

FILE_DEFAULT = LlmConfig(provider="claude", model="claude-opus-5-5", effort="medium", max_tokens=16000,
                         refusal_fallback=True)


# ----- .env parsing -----


def test_parse_env_text():
    text = """
# a comment
PLAIN=value
export EXPORTED=yes
QUOTED="has spaces # not a comment"
SINGLE='it is'
TRAILING=abc # a comment
EMPTY=
SPACED = padded
URL=http://localhost:11434/v1
"""
    assert parse_env_text(text, ".env") == {
        "PLAIN": "value", "EXPORTED": "yes", "QUOTED": "has spaces # not a comment", "SINGLE": "it is",
        "TRAILING": "abc", "EMPTY": "", "SPACED": "padded", "URL": "http://localhost:11434/v1",
    }


@pytest.mark.parametrize(
    "line, fragment",
    [
        ("just words", r"\.env:1: expected KEY=VALUE"),
        ("2BAD=x", "not a valid variable name"),
        ("MY KEY=x", "not a valid variable name"),
        ('OPEN="unclosed', "is not closed"),
    ],
)
def test_parse_env_text_rejects(line, fragment):
    with pytest.raises(ConfigError, match=fragment):
        parse_env_text(line, ".env")


def test_load_env_file_never_overrides_the_real_environment(tmp_path):
    path = tmp_path / ".env"
    path.write_text("FROM_FILE=file\nALREADY=file\nBLANK_IN_SHELL=file\nEMPTY=\n")
    environ = {"ALREADY": "shell", "BLANK_IN_SHELL": ""}
    applied = load_env_file(path, environ)
    assert environ == {"ALREADY": "shell", "BLANK_IN_SHELL": "file", "FROM_FILE": "file"}
    assert sorted(applied) == ["BLANK_IN_SHELL", "FROM_FILE"]


def test_load_env_file_missing_file_is_fine(tmp_path):
    assert load_env_file(tmp_path / ".env", {}) == []


def test_shipped_env_example_parses_and_sets_nothing():
    from pathlib import Path

    example = Path(__file__).resolve().parents[1] / ".env.example"
    values = parse_env_text(example.read_text(), str(example))
    assert "PARITY_LLM_PROVIDER" in values and "ANTHROPIC_API_KEY" in values
    assert all(value == "" for value in values.values()), "the example must not ship real values"
    for preset in PRESETS.values():
        if preset.key_env:
            assert preset.key_env in values, f"{preset.key_env} is missing from .env.example"


# ----- choosing the LLM -----


def test_presets_cover_exactly_the_configurable_providers():
    assert set(PRESETS) == set(LLM_PROVIDERS)


def test_file_defaults_apply_with_an_empty_environment():
    settings = resolve_llm(FILE_DEFAULT, {})
    assert (settings.provider, settings.kind, settings.model) == ("claude", "claude", "claude-opus-5-5")
    assert (settings.effort, settings.max_tokens, settings.structured) == ("medium", 16000, "json_schema")
    assert settings.temperature is None and settings.base_url == ""
    assert settings.describe() == "claude: claude-opus-5-5"


def test_environment_switches_provider_and_model():
    settings = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "openai", "PARITY_LLM_MODEL": "some-model"})
    assert (settings.provider, settings.kind, settings.model) == ("openai", "openai", "some-model")
    assert (settings.key_env, settings.key_required, settings.base_url) == ("OPENAI_API_KEY", True, "")


def test_presets_fill_in_the_address_and_key_name():
    ollama = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "local-model"})
    assert (ollama.base_url, ollama.key_env, ollama.key_required) == ("http://127.0.0.1:11434/v1", "", False)
    assert ollama.describe() == "ollama: local-model at http://127.0.0.1:11434/v1"
    groq = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "groq", "PARITY_LLM_MODEL": "m"})
    assert (groq.base_url, groq.key_env) == ("https://api.groq.com/openai/v1", "GROQ_API_KEY")


def test_base_url_override_and_compatible_provider():
    custom = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "compatible", "PARITY_LLM_MODEL": "m",
                                        "PARITY_LLM_BASE_URL": "http://localhost:1234/v1"})
    assert (custom.base_url, custom.key_env, custom.key_required) == ("http://localhost:1234/v1", "PARITY_LLM_API_KEY", False)
    moved = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "m",
                                       "PARITY_LLM_BASE_URL": "http://10.0.0.5:11434/v1"})
    assert moved.base_url == "http://10.0.0.5:11434/v1"


def test_switching_only_the_model_keeps_the_file_provider():
    assert resolve_llm(FILE_DEFAULT, {"PARITY_LLM_MODEL": "claude-haiku-5-5"}).model == "claude-haiku-5-5"


def test_optional_settings():
    settings = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "openai", "PARITY_LLM_MODEL": "m",
                                          "PARITY_LLM_STRUCTURED": "json_object", "PARITY_LLM_TEMPERATURE": "0"})
    assert (settings.structured, settings.temperature) == ("json_object", 0.0)
    assert settings.reasoning is None
    local = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "m",
                                       "PARITY_LLM_REASONING": "none"})
    assert local.reasoning == "none"
    assert local.describe() == "ollama: m at http://127.0.0.1:11434/v1, reasoning none"
    assert local.headers == {}
    muse = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "compatible", "PARITY_LLM_MODEL": "muse-spark-1.3",
                                      "PARITY_LLM_BASE_URL": "http://127.0.0.1:8787/v1",
                                      "PARITY_LLM_HEADERS": " x-muse-thread = new ; x-muse-timeout-ms=300000 ;"})
    assert muse.headers == {"x-muse-thread": "new", "x-muse-timeout-ms": "300000"}
    assert muse.request_id is False
    checked = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "compatible", "PARITY_LLM_MODEL": "m",
                                         "PARITY_LLM_BASE_URL": "http://127.0.0.1:8787/v1",
                                         "PARITY_LLM_REQUEST_ID": "on"})
    assert checked.request_id is True and checked.describe().endswith(", request ids checked")
    assert muse.describe() == ("compatible: muse-spark-1.3 at http://127.0.0.1:8787/v1, "
                               "headers x-muse-thread, x-muse-timeout-ms")
    claude = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_EFFORT": "high", "PARITY_LLM_MAX_TOKENS": "8000"})
    assert (claude.effort, claude.max_tokens) == ("high", 8000)


def test_blank_variables_count_as_unset():
    assert resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "  ", "PARITY_LLM_MODEL": ""}).provider == "claude"


@pytest.mark.parametrize(
    "env, fragment",
    [
        ({"PARITY_LLM_PROVIDER": "skynet"}, "provider 'skynet' is unknown"),
        ({"PARITY_LLM_PROVIDER": "openai"}, "PARITY_LLM_MODEL must be set"),
        ({"PARITY_LLM_PROVIDER": "compatible", "PARITY_LLM_MODEL": "m"}, "needs PARITY_LLM_BASE_URL"),
        ({"PARITY_LLM_PROVIDER": "compatible", "PARITY_LLM_MODEL": "m", "PARITY_LLM_BASE_URL": "localhost:1234"},
         "must start with http"),
        ({"PARITY_LLM_BASE_URL": "http://x"}, "not used with provider 'claude'"),
        ({"PARITY_LLM_TEMPERATURE": "0"}, "not used with provider 'claude'"),
        ({"PARITY_LLM_REASONING": "none"}, "PARITY_LLM_REASONING is not used with provider 'claude'"),
        ({"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "m", "PARITY_LLM_REQUEST_ID": "yes"},
         "must be 'on' or 'off'"),
        ({"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "m", "PARITY_LLM_HEADERS": "x-muse-thread"},
         "must look like name=value"),
        ({"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "m", "PARITY_LLM_HEADERS": "bad name=1"},
         "not a valid header name"),
        ({"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "m", "PARITY_LLM_HEADERS": "Authorization=x"},
         "cannot be overridden"),
        ({"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "m", "PARITY_LLM_HEADERS": "x-a=1;X-A=2"},
         "given twice"),
        ({"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "m", "PARITY_LLM_REASONING": "off"}, "'off' is unknown"),
        ({"PARITY_LLM_EFFORT": "extreme"}, "effort 'extreme' is unknown"),
        ({"PARITY_LLM_STRUCTURED": "xml"}, "'xml' is unknown"),
        ({"PARITY_LLM_MAX_TOKENS": "lots"}, "positive whole number"),
        ({"PARITY_LLM_MAX_TOKENS": "0"}, "positive whole number"),
        ({"PARITY_LLM_PROVIDER": "openai", "PARITY_LLM_MODEL": "m", "PARITY_LLM_TEMPERATURE": "hot"}, "from 0 to 2"),
        ({"PARITY_LLM_PROVIDER": "openai", "PARITY_LLM_MODEL": "m", "PARITY_LLM_TEMPERATURE": "3"}, "from 0 to 2"),
    ],
)
def test_bad_settings_are_rejected(env, fragment):
    with pytest.raises(ConfigError, match=fragment):
        resolve_llm(FILE_DEFAULT, env)


def test_missing_required_key_is_reported_with_the_variable_name():
    env = {"PARITY_LLM_PROVIDER": "openai", "PARITY_LLM_MODEL": "m"}
    with pytest.raises(ConfigError, match=r"add OPENAI_API_KEY=\.\.\. to the \.env file"):
        build_client(resolve_llm(FILE_DEFAULT, env), env)


def test_build_client_picks_the_client_class():
    pytest.importorskip("openai")
    pytest.importorskip("anthropic")
    env = {"PARITY_LLM_PROVIDER": "ollama", "PARITY_LLM_MODEL": "local-model"}
    assert type(build_client(resolve_llm(FILE_DEFAULT, env), env)).__name__ == "OpenAIStyleClient"
    env = {"ANTHROPIC_API_KEY": "test-key"}
    client = build_client(resolve_llm(FILE_DEFAULT, env), env)
    assert type(client).__name__ == "ClaudeClient" and client.name == "claude:claude-opus-5-5"
