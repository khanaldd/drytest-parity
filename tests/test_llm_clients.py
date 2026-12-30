"""Both LLM clients, driven through their real SDKs against a local fake API server.

No real service is contacted and no key is needed. These tests prove the request
each client sends and how it handles each kind of reply. They cannot prove that a
real model behaves well.
"""

import json
from pathlib import Path
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from helpers import FakeDriver

from parity.config import Limits, LlmConfig
from parity.errors import ConfigError, EnvError, PolicyError
from parity.llm_select import build_client, resolve_llm
from parity.loop import run_steps
from parity.models import COMPLETED
from parity.policy import DECISION_SCHEMA, LLMPolicy

FILE_DEFAULT = LlmConfig(provider="claude", model="claude-opus-5-5", effort="medium", max_tokens=16000,
                         refusal_fallback=True)


@contextmanager
def fake_api(respond):
    """Serve `respond(method, path, headers, body) -> (status, json)` on a free local port."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def _serve(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if length else None
            record = {"method": method, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()},
                      "body": body}
            seen.append(record)
            status, payload, *extra = respond(method, self.path, record["headers"], body)
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            for key, value in (extra[0] if extra else {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            self._serve("GET")

        def do_POST(self):  # noqa: N802
            self._serve("POST")

        def log_message(self, *args):
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", seen
    finally:
        server.shutdown()
        server.server_close()


def decision(**overrides):
    base = {"intent": "do it", "action": "click", "element": 1, "text": "", "submit": False,
            "direction": "none", "reason": ""}
    base.update(overrides)
    return json.dumps(base)


JOURNEY = [
    decision(intent="Enter the title", action="type", element=0, text="Hello"),
    decision(intent="Save it", action="click", element=1),
    decision(intent="Finish", action="done", element=-1, reason="the saved screen is shown"),
]
LIMITS = Limits(max_steps=6, max_stall=3, decision_retries=1)


# =====================================================================
# OpenAI-style client
# =====================================================================

pytest.importorskip("openai")


def chat_reply(content, finish_reason="stop", refusal=None):
    message = {"role": "assistant", "content": content}
    if refusal is not None:
        message["refusal"] = refusal
    return 200, {
        "id": "chatcmpl-1", "object": "chat.completion", "created": 0, "model": "test-model",
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    }


def openai_error(status, message):
    return status, {"error": {"message": message, "type": "invalid_request_error", "code": None}}


def openai_client(base_url, **env):
    environment = {"PARITY_LLM_PROVIDER": "compatible", "PARITY_LLM_MODEL": "test-model",
                   "PARITY_LLM_BASE_URL": base_url + "/v1", "PARITY_LLM_API_KEY": "secret-key", **env}
    return build_client(resolve_llm(FILE_DEFAULT, environment), environment)


def test_openai_decide_sends_schema_and_returns_the_reply():
    with fake_api(lambda *_: chat_reply(decision())) as (url, seen):
        client = openai_client(url)
        assert client.decide("SYSTEM", "USER", DECISION_SCHEMA) == decision()
    request = seen[0]
    assert (request["method"], request["path"]) == ("POST", "/v1/chat/completions")
    assert request["headers"]["authorization"] == "Bearer secret-key"
    body = request["body"]
    assert body["model"] == "test-model"
    assert body["messages"][0]["role"] == "system" and body["messages"][0]["content"].startswith("SYSTEM")
    assert "one JSON object" in body["messages"][0]["content"] and '"direction" (one of "up", "down", "left", "right", "none")' in body["messages"][0]["content"]
    assert body["messages"][1] == {"role": "user", "content": "USER"}
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == DECISION_SCHEMA
    assert body["response_format"]["json_schema"]["strict"] is True
    assert "temperature" not in body and "max_tokens" not in body
    assert client.usage() == {"calls": 1, "input_tokens": 100, "output_tokens": 20}
    assert client.name == "compatible:test-model"


def test_openai_extra_headers_are_sent_with_every_request():
    with fake_api(lambda *_: chat_reply(decision())) as (url, seen):
        client = openai_client(url, PARITY_LLM_HEADERS="x-muse-thread=new; X-Trace=parity")
        client.decide("S", "U", DECISION_SCHEMA)
        client.decide("S", "U", DECISION_SCHEMA)
        openai_client(url).decide("S", "U", DECISION_SCHEMA)
    assert [request["headers"].get("x-muse-thread") for request in seen] == ["new", "new", None]
    assert seen[0]["headers"]["x-trace"] == "parity"
    assert seen[0]["headers"]["authorization"] == "Bearer secret-key"  # the key header is untouched


def test_openai_reasoning_effort_is_sent_only_when_configured():
    with fake_api(lambda *_: chat_reply(decision())) as (url, seen):
        openai_client(url).decide("S", "U", DECISION_SCHEMA)
        openai_client(url, PARITY_LLM_REASONING="none").decide("S", "U", DECISION_SCHEMA)
    assert "reasoning_effort" not in seen[0]["body"]
    assert seen[1]["body"]["reasoning_effort"] == "none"


def test_openai_rejected_reasoning_effort_is_named_in_the_error():
    with fake_api(lambda *_: openai_error(400, "unknown field reasoning_effort")) as (url, seen):
        client = openai_client(url, PARITY_LLM_REASONING="low")
        with pytest.raises(PolicyError, match="PARITY_LLM_REASONING"):
            client.decide("S", "U", DECISION_SCHEMA)
    assert seen and all(request["body"]["reasoning_effort"] == "low" for request in seen)


def test_openai_temperature_is_sent_only_when_configured():
    with fake_api(lambda *_: chat_reply(decision())) as (url, seen):
        openai_client(url, PARITY_LLM_TEMPERATURE="0").decide("S", "U", DECISION_SCHEMA)
    assert seen[0]["body"]["temperature"] == 0.0


def test_openai_steps_down_when_the_service_rejects_a_reply_format():
    def respond(method, path, headers, body):
        mode = (body.get("response_format") or {}).get("type")
        if mode in ("json_schema", "json_object"):
            return openai_error(400, f"response_format {mode} is not supported by this model")
        return chat_reply("Here you go:\n```json\n" + decision() + "\n```")

    with fake_api(respond) as (url, seen):
        client = openai_client(url)
        first = client.decide("S", "U", DECISION_SCHEMA)
        assert [(r["body"].get("response_format") or {}).get("type") for r in seen] == ["json_schema", "json_object", None]
        assert client.structured_mode == "none"
        client.decide("S", "U", DECISION_SCHEMA)
        assert len(seen) == 4, "the working mode must be remembered"
    # The fenced reply still becomes a valid decision through the normal checks.
    from parity.policy import parse_decision

    assert parse_decision(first).element == 1


def test_openai_bad_request_in_the_last_mode_is_a_policy_error():
    with fake_api(lambda *_: openai_error(400, "context length exceeded")) as (url, seen):
        with pytest.raises(PolicyError, match="context length exceeded"):
            openai_client(url, PARITY_LLM_STRUCTURED="none").decide("S", "U", DECISION_SCHEMA)
        assert len(seen) == 1


def test_openai_wrong_key_and_unknown_model_are_configuration_errors():
    with fake_api(lambda *_: openai_error(401, "invalid api key")) as (url, _):
        with pytest.raises(ConfigError, match="rejected the API key; check PARITY_LLM_API_KEY"):
            openai_client(url).decide("S", "U", DECISION_SCHEMA)
    with fake_api(lambda *_: openai_error(404, "model not found")) as (url, _):
        with pytest.raises(ConfigError, match="does not know model 'test-model'"):
            openai_client(url).decide("S", "U", DECISION_SCHEMA)


@pytest.mark.parametrize(
    "reply, fragment",
    [
        (chat_reply(decision(), finish_reason="length"), "cut off"),
        (chat_reply(None, refusal="I cannot help with that"), "declined to answer"),
        (chat_reply(""), "empty reply"),
        (chat_reply(decision(), finish_reason="content_filter"), "content filter"),
    ],
)
def test_openai_unusable_replies_are_policy_errors(reply, fragment):
    with fake_api(lambda *_: reply) as (url, _):
        with pytest.raises(PolicyError, match=fragment):
            openai_client(url).decide("S", "U", DECISION_SCHEMA)


def test_openai_slow_reply_is_a_failed_call_not_a_configuration_error():
    # dev-04 t004: a Muse reply over the 180 s limit was reported as a wrong address and stopped the campaign.
    import openai
    url = "http://127.0.0.1:9"
    with openai.DefaultHttpxClient() as http_client:
        request = http_client.build_request("POST", url)
    client = openai_client(url)
    inner = getattr(client, "_inner", client)

    def slow():
        raise openai.APITimeoutError(request=request)

    def unreachable():
        raise openai.APIConnectionError(request=request)

    with pytest.raises(PolicyError, match="time limit"):
        inner._call(slow)
    with pytest.raises(ConfigError, match="could not connect"):
        inner._call(unreachable)


def test_openai_preflight():
    models = (200, {"object": "list", "data": [{"id": "test-model", "object": "model", "created": 0, "owned_by": "x"}]})
    with fake_api(lambda *_: models) as (url, seen):
        openai_client(url).preflight()
        assert (seen[0]["method"], seen[0]["path"]) == ("GET", "/v1/models")
    with fake_api(lambda *_: openai_error(404, "no such endpoint")) as (url, _):
        openai_client(url).preflight()  # a service without a model list is not an error
    with fake_api(lambda *_: openai_error(401, "invalid api key")) as (url, _):
        with pytest.raises(ConfigError, match="rejected the API key"):
            openai_client(url).preflight()


def test_openai_client_drives_a_whole_journey():
    replies = iter(JOURNEY)
    with fake_api(lambda *_: chat_reply(next(replies))) as (url, seen):
        driver = FakeDriver()
        policy = LLMPolicy(openai_client(url), LIMITS.decision_retries)
        result = run_steps(driver=driver, policy=policy, goal="save the title 'Hello'", hints=[], limits=LIMITS, log=lambda _m: None)
    assert result.status == COMPLETED
    assert driver.saved and driver.title == "Hello"
    assert '[1] button "Save"' in seen[0]["body"]["messages"][1]["content"]
    assert policy.usage()["calls"] == 3


def test_openai_client_retries_a_rule_breaking_decision_with_the_reason():
    replies = iter([decision(element=4), decision(action="done", element=-1, reason="ok")])  # 4 is disabled
    with fake_api(lambda *_: chat_reply(next(replies))) as (url, seen):
        policy = LLMPolicy(openai_client(url), decision_retries=1)
        result = run_steps(driver=FakeDriver(), policy=policy, goal="g", hints=[], limits=LIMITS, log=lambda _m: None)
    assert result.status == COMPLETED
    assert "element 4 is disabled" in seen[1]["body"]["messages"][1]["content"]


# =====================================================================
# Claude client
# =====================================================================

pytest.importorskip("anthropic")


def claude_reply(text, stop_reason="end_turn"):
    return 200, {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": text}], "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 200, "output_tokens": 30},
    }


def claude_error(status, kind, message):
    return status, {"type": "error", "error": {"type": kind, "message": message}}


@pytest.fixture
def claude(monkeypatch):
    """Build a ClaudeClient that talks to a fake server."""

    def make(base_url, **env):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-key")
        monkeypatch.setenv("ANTHROPIC_BASE_URL", base_url)
        monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
        environment = {"ANTHROPIC_API_KEY": "secret-key", **env}
        return build_client(resolve_llm(FILE_DEFAULT, environment), environment)

    return make


def test_claude_decide_sends_the_schema_effort_and_fallback(claude):
    with fake_api(lambda *_: claude_reply(decision())) as (url, seen):
        client = claude(url)
        assert client.decide("SYSTEM", "USER", DECISION_SCHEMA) == decision()
    request = seen[0]
    assert request["method"] == "POST" and request["path"].startswith("/v1/messages")
    assert request["headers"]["authorization"] == "Bearer secret-key"
    assert "server-side-fallback-2026-07-01" in request["headers"]["anthropic-beta"]
    body = request["body"]
    assert (body["model"], body["max_tokens"]) == ("claude-opus-5-5", 16000)
    assert body["system"] == [{"type": "text", "text": "SYSTEM", "cache_control": {"type": "ephemeral"}}]
    assert body["messages"] == [{"role": "user", "content": "USER"}]
    assert body["output_config"] == {"effort": "medium", "format": {"type": "json_schema", "schema": DECISION_SCHEMA}}
    assert body["fallbacks"] == "default"
    assert "thinking" not in body and "temperature" not in body
    assert client.usage() == {"calls": 1, "input_tokens": 200, "output_tokens": 30}


def test_claude_environment_overrides_model_and_effort(claude):
    with fake_api(lambda *_: claude_reply(decision())) as (url, seen):
        claude(url, PARITY_LLM_MODEL="claude-haiku-5-5", PARITY_LLM_EFFORT="low", PARITY_LLM_MAX_TOKENS="4000").decide(
            "S", "U", DECISION_SCHEMA)
    body = seen[0]["body"]
    assert (body["model"], body["max_tokens"], body["output_config"]["effort"]) == ("claude-haiku-5-5", 4000, "low")
    assert "fallbacks" not in body and "server-side-fallback" not in seen[0]["headers"].get("anthropic-beta", "")


def test_claude_counts_the_kept_instructions_as_input(claude):
    status, data = claude_reply(decision())
    data["usage"].update(input_tokens=100, cache_creation_input_tokens=0, cache_read_input_tokens=2000)
    with fake_api(lambda *_: (status, data)) as (url, _):
        client = claude(url)
        client.decide("S", "U", DECISION_SCHEMA)
    assert client.usage()["input_tokens"] == 2100


def test_the_api_check_uses_the_tools_own_client_and_hides_the_key(claude, monkeypatch, capsys):
    import sys
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent.parent / "scripts"))
    sys.modules.pop("api_check", None)
    import api_check

    for name in ("PARITY_LLM_PROVIDER", "PARITY_LLM_MODEL", "PARITY_LLM_BASE_URL", "PARITY_LLM_HEADERS"):
        monkeypatch.delenv(name, raising=False)
    good = {**json.loads(decision()), "action": "click", "element": 1, "memory": 0}
    with fake_api(lambda *_: claude_reply(json.dumps(good))) as (url, seen):
        claude(url)
        assert api_check.main() == 0
    assert seen[-1]["body"]["model"] == "claude-haiku-5-5" and "the right step" in capsys.readouterr().out
    with fake_api(lambda *_: claude_error(400, "invalid_request_error", "Your credit balance is too low, secret-key")) as (url, _):
        claude(url)
        assert api_check.main() == 1
    said = capsys.readouterr().out
    assert "credit balance" in said and "secret-key" not in said


def test_claude_without_refusal_fallback_uses_the_plain_endpoint(monkeypatch):
    with fake_api(lambda *_: claude_reply(decision())) as (url, seen):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-key")
        monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
        from dataclasses import replace

        settings = resolve_llm(replace(FILE_DEFAULT, refusal_fallback=False), {})
        build_client(settings, {}).decide("S", "U", DECISION_SCHEMA)
    assert "fallbacks" not in seen[0]["body"]
    assert "server-side-fallback" not in seen[0]["headers"].get("anthropic-beta", "")


@pytest.mark.parametrize("stop_reason, fragment", [("refusal", "declined to answer"), ("max_tokens", "cut off")])
def test_claude_unusable_replies_are_policy_errors(claude, stop_reason, fragment):
    with fake_api(lambda *_: claude_reply(decision(), stop_reason)) as (url, _):
        with pytest.raises(PolicyError, match=fragment):
            claude(url).decide("S", "U", DECISION_SCHEMA)


def test_claude_wrong_key_and_unknown_model_are_configuration_errors(claude):
    with fake_api(lambda *_: claude_error(401, "authentication_error", "invalid x-api-key")) as (url, _):
        with pytest.raises(ConfigError, match="rejected the credentials"):
            claude(url).decide("S", "U", DECISION_SCHEMA)
    with fake_api(lambda *_: claude_error(404, "not_found_error", "model: nope")) as (url, _):
        with pytest.raises(ConfigError, match="does not know model"):
            claude(url).decide("S", "U", DECISION_SCHEMA)
    with fake_api(lambda *_: claude_error(400, "invalid_request_error", "bad field")) as (url, _):
        with pytest.raises(PolicyError, match="rejected the request: .*bad field"):
            claude(url).decide("S", "U", DECISION_SCHEMA)


def test_claude_preflight_checks_the_model(claude):
    model = (200, {"id": "claude-opus-5-5", "type": "model", "display_name": "Claude Opus 5.5",
                   "created_at": "2026-01-01T00:00:00Z"})
    with fake_api(lambda *_: model) as (url, seen):
        claude(url).preflight()
        assert (seen[0]["method"], seen[0]["path"]) == ("GET", "/v1/models/claude-opus-5-5")
    with fake_api(lambda *_: claude_error(401, "authentication_error", "invalid x-api-key")) as (url, _):
        with pytest.raises(ConfigError, match="rejected the credentials"):
            claude(url).preflight()


def test_claude_with_no_credentials_fails_before_sending_anything(monkeypatch):
    with fake_api(lambda *_: claude_reply(decision())) as (url, seen):
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
        monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
        monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", "/nonexistent-parity-test")
        monkeypatch.setenv("HOME", "/nonexistent-parity-test")
        # Depending on how the SDK looks for a profile, this fails when the client is
        # built or on its first call. Either way it must be the same clear error.
        with pytest.raises(ConfigError, match="no Claude credentials were found"):
            build_client(resolve_llm(FILE_DEFAULT, {}), {}).preflight()
        assert seen == []


def test_claude_client_drives_a_whole_journey(claude):
    replies = iter(JOURNEY)
    with fake_api(lambda *_: claude_reply(next(replies))) as (url, seen):
        driver = FakeDriver()
        policy = LLMPolicy(claude(url), LIMITS.decision_retries)
        result = run_steps(driver=driver, policy=policy, goal="save the title 'Hello'", hints=[], limits=LIMITS, log=lambda _m: None)
    assert result.status == COMPLETED
    assert driver.saved and driver.title == "Hello"
    assert "save the title 'Hello'" in seen[0]["body"]["messages"][0]["content"]
    assert policy.usage() == {"calls": 3, "input_tokens": 600, "output_tokens": 90}



# ----- request ids (PARITY_LLM_REQUEST_ID) -----


def _request_id_in(body):
    text = body["messages"][1]["content"]
    marker = "REQUEST ID: "
    return text[text.index(marker) + len(marker):].split("\n", 1)[0]


def _client_with_ids(url, ids, sleeps):
    from parity.llm_guard import RequestIdGuard
    from parity.llm_openai import OpenAIStyleClient

    environment = {"PARITY_LLM_PROVIDER": "compatible", "PARITY_LLM_MODEL": "test-model",
                   "PARITY_LLM_BASE_URL": url + "/v1", "PARITY_LLM_API_KEY": "k", "PARITY_LLM_REQUEST_ID": "on"}
    settings = resolve_llm(FILE_DEFAULT, environment)
    numbers = iter(ids)
    return RequestIdGuard(OpenAIStyleClient(settings, "k"), "compatible",
                          new_id=lambda: next(numbers), sleep=sleeps.append)


def _decision_with(request_id, **overrides):
    data = json.loads(decision(**overrides))
    if request_id is not None:
        data["request_id"] = request_id
    return json.dumps(data)


def test_request_id_is_sent_checked_and_removed():
    def respond(_method, _path, _headers, body):
        return chat_reply(_decision_with(_request_id_in(body)))

    with fake_api(respond) as (url, seen):
        client = _client_with_ids(url, ["abc123"], [])
        reply = client.decide("S", "U", DECISION_SCHEMA)
    assert json.loads(reply) == json.loads(decision())  # the id is gone; parse_decision sees the plain decision
    body = seen[0]["body"]
    assert body["messages"][1]["content"].startswith("U\n\nREQUEST ID: abc123")
    schema = body["response_format"]["json_schema"]["schema"]
    assert "request_id" in schema["required"] and schema["properties"]["request_id"] == {"type": "string"}
    assert '"request_id" (a string)' in body["messages"][0]["content"]
    assert client.usage()["stale_replies"] == 0


def test_a_stale_reply_is_asked_for_again():
    replies = iter([_decision_with("old-id", intent="Confirm the new repository was created", action="done",
                                   element=-1), None])

    def respond(_method, _path, _headers, body):
        stale = next(replies)
        return chat_reply(stale if stale is not None else _decision_with(_request_id_in(body)))

    sleeps = []
    with fake_api(respond) as (url, seen):
        client = _client_with_ids(url, ["fresh1"], sleeps)
        reply = client.decide("S", "U", DECISION_SCHEMA)
    assert json.loads(reply)["action"] == "click"
    assert len(seen) == 2 and sleeps == [1.0]
    assert client.usage()["stale_replies"] == 1
    assert client.usage()["calls"] == 2


def test_replies_that_never_repeat_the_id_stop_the_step():
    with fake_api(lambda *_: chat_reply(_decision_with("old-id"))) as (url, seen):
        client = _client_with_ids(url, ["fresh1"], [])
        with pytest.raises(EnvError, match="answered 5 times without this request's id.*'old-id'"):
            client.decide("S", "U", DECISION_SCHEMA)
    assert len(seen) == 5
    assert client.usage()["stale_replies"] == 5


def test_a_reply_without_any_id_counts_as_stale():
    with fake_api(lambda *_: chat_reply(decision())) as (url, seen):
        client = _client_with_ids(url, ["fresh1"], [])
        with pytest.raises(EnvError, match="last id seen: None"):
            client.decide("S", "U", DECISION_SCHEMA)


def test_a_reply_that_is_not_json_is_asked_for_again_with_a_new_id():
    # transdroid-618: prose went straight back to the policy, which resent the same prompt to the same
    # stuck session. The guard now retries with a fresh request id, then returns the last reply so the
    # policy can log its head.
    ids = [f"fresh{n}" for n in range(1, 6)]
    with fake_api(lambda *_: chat_reply("Hey there, good to see you.")) as (url, seen):
        client = _client_with_ids(url, ids, [])
        assert client.decide("S", "U", DECISION_SCHEMA) == "Hey there, good to see you."
    assert len(seen) == 5
    assert [_request_id_in(call["body"]) for call in seen] == ids
    assert client.usage()["non_json_replies"] == 5


def test_a_non_json_reply_then_a_valid_one_succeeds_inside_the_guard():
    replies = iter(["prose, no json", "more prose", None])

    def respond(_method, _path, _headers, body):
        reply = next(replies)
        return chat_reply(reply if reply is not None else _decision_with(_request_id_in(body)))

    with fake_api(respond) as (url, seen):
        client = _client_with_ids(url, ["id1", "id2", "id3"], [])
        reply = client.decide("S", "U", DECISION_SCHEMA)
    assert json.loads(reply)["action"] == "click"
    assert [_request_id_in(call["body"]) for call in seen] == ["id1", "id2", "id3"]
    assert client.usage()["non_json_replies"] == 2


def test_request_ids_are_off_by_default():
    with fake_api(lambda *_: chat_reply(decision())) as (url, seen):
        client = openai_client(url)
        client.decide("S", "U", DECISION_SCHEMA)
    assert "REQUEST ID" not in seen[0]["body"]["messages"][1]["content"]
    assert "request_id" not in seen[0]["body"]["response_format"]["json_schema"]["schema"]["properties"]
    assert "stale_replies" not in client.usage()


def test_build_client_wraps_any_provider_when_request_ids_are_on(claude):
    from parity.llm_guard import RequestIdGuard

    def respond(_method, _path, _headers, body):
        text = body["messages"][0]["content"]
        rid = text[text.index("REQUEST ID: ") + 12:].split("\n", 1)[0]
        return claude_reply(_decision_with(rid))

    with fake_api(respond) as (url, seen):
        client = claude(url, PARITY_LLM_REQUEST_ID="on")
        assert isinstance(client, RequestIdGuard)
        assert json.loads(client.decide("S", "U", DECISION_SCHEMA))["action"] == "click"
    schema = seen[0]["body"]["output_config"]["format"]["schema"]
    assert "request_id" in schema["required"]
    assert client.usage()["stale_replies"] == 0 and client.usage()["calls"] == 1


def test_claude_sends_extra_headers(claude):
    with fake_api(lambda *_: claude_reply(decision())) as (url, seen):
        claude(url, PARITY_LLM_HEADERS="x-trace=parity").decide("S", "U", DECISION_SCHEMA)
    assert seen[0]["headers"]["x-trace"] == "parity"
    assert seen[0]["headers"]["authorization"] == "Bearer secret-key"


def test_switching_provider_needs_no_other_change():
    # The same .env lines work whichever provider is chosen: headers and request ids are generic.
    for provider, extra in (("claude", {}), ("openai", {"PARITY_LLM_MODEL": "m"}), ("ollama", {"PARITY_LLM_MODEL": "m"}),
                            ("compatible", {"PARITY_LLM_MODEL": "m", "PARITY_LLM_BASE_URL": "http://127.0.0.1:1/v1"})):
        settings = resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": provider, "PARITY_LLM_HEADERS": "x-a=1",
                                              "PARITY_LLM_REQUEST_ID": "on", **extra})
        assert settings.headers == {"x-a": "1"} and settings.request_id is True


# ----- Muse side chats: one per journey -----


def _muse_environment(url, **extra):
    return {"PARITY_LLM_PROVIDER": "compatible", "PARITY_LLM_MODEL": "test-model",
            "PARITY_LLM_BASE_URL": url + "/v1", "PARITY_LLM_API_KEY": "k", **extra}


def _fake_muse(thread_url):
    """A stand-in for muse-harness: chat replies, and the address of the chat it is showing."""
    def respond(method, path, _headers, _body):
        if method == "GET" and path.startswith("/v1/muse/chat"):
            return 200, {"messages": [], "count": 0, "threadUrl": thread_url}
        return 200, {
            "id": "chatcmpl-1", "object": "chat.completion", "created": 0, "model": "test-model",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": decision()}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
        }

    return respond


def test_one_run_opens_one_muse_side_chat_and_every_journey_stays_in_it():
    from parity.llm_openai import MuseChat, OpenAIStyleClient

    chat = "https://muse.ai/thread/0f0e0d0c-0b0a-0908-0706-050403020100"
    with fake_api(_fake_muse(chat)) as (url, seen):
        settings = resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_SIDECHAT="on"))
        assert "one Muse side chat per tested app" in settings.describe()
        run_chat = MuseChat()  # what the orchestrator shares between the clients of one run
        for _journey in range(3):  # the orchestrator builds a new client for each journey
            client = OpenAIStyleClient(settings, "k", run_chat)
            for _step in range(3):
                client.decide("system", "user", DECISION_SCHEMA)
            assert client.chat_url == chat and client.session_notes == []
    posts = [record["headers"] for record in seen if record["method"] == "POST"]
    # One new side chat for the whole run, then every request of every journey continues in it.
    assert [(h.get("x-muse-thread"), h.get("x-muse-chat")) for h in posts] == (
        [("new", None)] + [(None, chat)] * 8)
    assert [record["path"] for record in seen if record["method"] == "GET"] == ["/v1/muse/chat?max=1"]
    # A client on its own (no shared chat) still works, with a chat of its own.
    with fake_api(_fake_muse(chat)) as (url2, seen2):
        alone = OpenAIStyleClient(resolve_llm(FILE_DEFAULT, _muse_environment(url2, PARITY_LLM_SIDECHAT="on")), "k")
        alone.decide("system", "user", DECISION_SCHEMA)
        alone.decide("system", "user", DECISION_SCHEMA)
    assert [r["headers"].get("x-muse-thread") for r in seen2 if r["method"] == "POST"] == ["new", None]


def test_report_stage_confirms_a_distinct_muse_thread_before_returning_a_decision(tmp_path, monkeypatch):
    from parity.errors import EnvError
    from parity.llm_openai import MuseChat, OpenAIStyleClient

    ledger = tmp_path / "used-chat-hashes"
    thread = "https://example.test/thread/distinct-test-thread"
    with fake_api(_fake_muse(thread)) as (url, seen):
        settings = resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_SIDECHAT="on"))
        def stage():
            chat = MuseChat(require_fresh=True, report_sessions=ledger)
            chat.previous_url = "https://example.test/thread/prior"
            client = OpenAIStyleClient(settings, "k", chat)
            monkeypatch.setattr(client, "_read_chat", lambda: (200, {"threadUrl": thread}))
            return client
        first = stage()
        first.decide("system", "task", DECISION_SCHEMA)
        assert len(ledger.read_text().strip()) == 64 and "thread" not in ledger.read_text()
        with pytest.raises(EnvError, match="isolation failure"):
            stage().decide("system", "task", DECISION_SCHEMA)
        monkeypatch.setattr(first, "_read_chat", lambda: (200, {"threadUrl": thread + "-switched"}))
        with pytest.raises(EnvError, match="isolation failure"):
            first.decide("system", "task", DECISION_SCHEMA)
        assert len([e for e in seen if e["method"] == "POST"]) == 3


def test_pilot_pins_the_muse_gateway_and_skips_an_old_thread(monkeypatch):
    import openai

    from parity import llm_openai
    from parity.llm_openai import MuseChat, OpenAIStyleClient

    monkeypatch.setattr(llm_openai, "SIDECHAT_ADDRESS_PAUSE_S", 0)
    old = "https://muse.ai/thread/old"
    new = "https://muse.ai/thread/new"
    lookups = iter([old, old, new])

    def respond(method, path, headers, body):
        if headers.get("authorization") != "Bearer k":
            return openai_error(401, "Incorrect API key")
        if method == "GET" and path == "/v1/models":
            return 200, {"data": []}, {"x-muse-account": "8788"}
        assert headers.get("x-muse-account") == "8788"
        if method == "GET":
            return 200, {"threadUrl": next(lookups)}
        return chat_reply(decision())

    with fake_api(respond) as (url, seen):
        settings = resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_SIDECHAT="on"))
        client = OpenAIStyleClient(settings, "k", MuseChat(require_fresh=True))
        client.decide("system", "user", DECISION_SCHEMA)
        client.decide("system", "user", DECISION_SCHEMA)
        assert client.chat_url == new
    posts = [row["headers"] for row in seen if row["method"] == "POST"]
    assert [(row.get("x-muse-thread"), row.get("x-muse-chat")) for row in posts] == [
        ("new", None), (None, new),
    ]


def test_pilot_does_not_proceed_if_it_cannot_confirm_a_new_chat(monkeypatch):
    import openai

    from parity import llm_openai
    from parity.llm_openai import MuseChat, OpenAIStyleClient

    monkeypatch.setattr(llm_openai, "SIDECHAT_ADDRESS_PAUSE_S", 0)
    with fake_api(_fake_muse("https://muse.ai/thread/old")) as (url, seen):
        settings = resolve_llm(FILE_DEFAULT, _muse_environment(
            url, PARITY_LLM_SIDECHAT="on", PARITY_LLM_HEADERS="x-muse-account=8788",
        ))
        client = OpenAIStyleClient(settings, "k", MuseChat(require_fresh=True))
        with pytest.raises(PolicyError, match="could not verify that Muse opened a fresh chat"):
            client.decide("system", "user", DECISION_SCHEMA)
        with pytest.raises(PolicyError, match="no verified fresh Muse chat"):
            client.decide("system", "user", DECISION_SCHEMA)
    assert sum(record["method"] == "POST" for record in seen) == 1


def test_without_the_setting_no_muse_headers_are_sent():
    from parity.llm_openai import OpenAIStyleClient

    with fake_api(_fake_muse("https://muse.ai/thread/x")) as (url, seen):
        client = OpenAIStyleClient(resolve_llm(FILE_DEFAULT, _muse_environment(url)), "k")
        client.decide("system", "user", DECISION_SCHEMA)
    assert all("x-muse-thread" not in r["headers"] and "x-muse-chat" not in r["headers"] for r in seen)
    assert len(seen) == 1  # and the chat's address is not asked for


def test_the_side_chat_address_is_read_again_until_the_page_has_moved_to_it(monkeypatch):
    # Muse moves the page to the new side chat a moment after the reply: the first read can still give the
    # home page. The address is read again (up to SIDECHAT_ADDRESS_TRIES times), not given up at once.
    import openai

    from parity import llm_openai
    from parity.llm_openai import OpenAIStyleClient

    monkeypatch.setattr(llm_openai, "SIDECHAT_ADDRESS_PAUSE_S", 0.0)
    chat = "https://muse.ai/thread/11111111-2222-3333-4444-555555555555"
    answers = iter(["https://muse.ai/", "https://muse.ai/", chat])
    chat_replies = _fake_muse(chat)

    def respond(method, path, headers, body):
        if method == "GET" and path.startswith("/v1/muse/chat"):
            return 200, {"messages": [], "count": 0, "threadUrl": next(answers)}
        return chat_replies(method, path, headers, body)

    with fake_api(respond) as (url, seen):
        client = OpenAIStyleClient(resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_SIDECHAT="on")), "k")
        client.decide("system", "user", DECISION_SCHEMA)
        client.decide("system", "user", DECISION_SCHEMA)
    assert client.chat_url == chat and client.session_notes == []
    assert [r["path"] for r in seen if r["method"] == "GET"] == ["/v1/muse/chat?max=1"] * 3
    posts = [r["headers"] for r in seen if r["method"] == "POST"]
    assert posts[1].get("x-muse-chat") == chat  # the second request continues in the new chat


def test_a_harness_that_gives_no_chat_address_is_noted_and_never_reopens_a_new_chat(monkeypatch):
    import openai

    from parity import llm_openai
    from parity.llm_openai import OpenAIStyleClient

    monkeypatch.setattr(llm_openai, "SIDECHAT_ADDRESS_PAUSE_S", 0.0)
    with fake_api(_fake_muse("https://muse.ai/")) as (url, seen):  # the home page, not a thread
        client = OpenAIStyleClient(resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_SIDECHAT="on")), "k")
        client.decide("system", "user", DECISION_SCHEMA)
        client.decide("system", "user", DECISION_SCHEMA)
    posts = [r["headers"] for r in seen if r["method"] == "POST"]
    assert posts[0].get("x-muse-thread") == "new" and "x-muse-thread" not in posts[1]  # one new chat at most
    assert client.chat_url is None and "did not give the new side chat's address" in client.session_notes[0]


def test_the_sidechat_setting_is_checked():
    with pytest.raises(ConfigError, match="must be 'on' or 'off'"):
        resolve_llm(FILE_DEFAULT, _muse_environment("http://x", PARITY_LLM_SIDECHAT="yes"))
    with pytest.raises(ConfigError, match="is for muse-harness"):
        resolve_llm(FILE_DEFAULT, {"PARITY_LLM_PROVIDER": "claude", "PARITY_LLM_SIDECHAT": "on"})
    assert resolve_llm(FILE_DEFAULT, _muse_environment("http://x")).sidechat is False


def test_the_orchestrator_gives_every_journey_of_a_run_the_same_muse_chat(tmp_path, monkeypatch):
    from parity.config import load_config
    from parity.orchestrator import App

    chat = "https://muse.ai/thread/0f0e0d0c-0b0a-0908-0706-050403020100"
    with fake_api(_fake_muse(chat)) as (url, seen):
        for key, value in _muse_environment(url, PARITY_LLM_SIDECHAT="on").items():
            monkeypatch.setenv(key, value)
        lines: list[str] = []
        app = App(tmp_path, load_config(Path(__file__).resolve().parents[1] / "config" / "gitea"), lines.append)
        for _journey in range(3):
            policy = app.make_policy("llm", "j", "web", {})
            policy._client.decide("system", "user", DECISION_SCHEMA)
            from parity.models import RunRecord
            from parity.orchestrator import _account_llm
            run = RunRecord(journey_id="j", platform="web", goal="g", params={}, policy="llm",
                            usage={"calls": 1, "input_tokens": 1, "output_tokens": 1})
            _account_llm(app, run, "llm", "[web] j", policy)
    assert [r["headers"].get("x-muse-thread") for r in seen if r["method"] == "POST"] == ["new", None, None]
    named = [line for line in lines if "Muse side chat of this run" in line]
    assert len(named) == 1 and chat in named[0] and "every journey of this run is in it" in named[0]


def test_commands_of_one_bug_share_one_muse_chat_through_a_file(tmp_path):
    from parity.llm_openai import MuseChat

    file = tmp_path / "bugs" / "site.chat"
    chat = "https://muse.ai/thread/0f0e0d0c-0b0a-0908-0706-050403020100"
    first = MuseChat(file)
    assert (first.url, first.started) == (None, False)  # nothing yet: the first command opens the chat
    first.started = True
    first.remember(chat)
    assert file.read_text(encoding="utf-8").strip() == chat
    later = MuseChat(file)  # the next command (another process) continues in it
    assert (later.url, later.started) == (chat, True)
    file.write_text("garbage\n", encoding="utf-8")
    assert MuseChat(file).url is None  # only a thread address counts
    assert MuseChat().url is None  # no file: a chat of its own


def test_compact_repeat_sends_the_full_instructions_once_per_side_chat():
    from parity.llm_openai import REPEAT_INSTRUCTIONS, MuseChat, OpenAIStyleClient

    chat = "https://muse.ai/thread/0f0e0d0c-0b0a-0908-0706-050403020100"
    with fake_api(_fake_muse(chat)) as (url, seen):
        settings = resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_SIDECHAT="on",
                                                               PARITY_LLM_COMPACT_REPEAT="on"))
        assert "short instructions after the first step" in settings.describe()
        client = OpenAIStyleClient(settings, "k", MuseChat())
        for _ in range(3):
            client.decide("THE FULL INSTRUCTIONS", "user", DECISION_SCHEMA)
    systems = [r["body"]["messages"][0]["content"] for r in seen if r["method"] == "POST"]
    assert systems[0].startswith("THE FULL INSTRUCTIONS")
    assert all(s.startswith(REPEAT_INSTRUCTIONS) and "Reply format" in s for s in systems[1:])
    assert all("THE FULL INSTRUCTIONS" not in s for s in systems[1:])


def test_compact_repeat_needs_the_side_chat_and_is_off_by_default():
    with fake_api(_fake_muse("https://muse.ai/thread/0f0e0d0c-0b0a-0908-0706-050403020100")) as (url, _seen):
        assert resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_SIDECHAT="on")).compact_repeat is False
        with pytest.raises(ConfigError, match="needs PARITY_LLM_SIDECHAT=on"):
            resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_COMPACT_REPEAT="on"))
        with pytest.raises(ConfigError, match="must be 'on' or 'off'"):
            resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_SIDECHAT="on", PARITY_LLM_COMPACT_REPEAT="1"))


@pytest.mark.parametrize("server_error", [False, True])
@pytest.mark.parametrize("lost,isolated,calls", [(2, True, 3), (3, True, 3), (1, False, 1)])
def test_a_lost_reply_is_asked_for_again_in_a_report_run(tmp_path, monkeypatch, lost, isolated, calls, server_error):
    """KitchenOwl's website run ended because one reply never came (2026-12-22)."""
    import sys

    import openai

    from parity import llm_openai
    from parity.llm_openai import REPLY_SECONDS, MuseChat, OpenAIStyleClient

    monkeypatch.setattr(llm_openai.time, "sleep", lambda seconds: None)
    settings = resolve_llm(FILE_DEFAULT, _muse_environment("http://127.0.0.1:9", PARITY_LLM_SIDECHAT="off"))
    client = OpenAIStyleClient(settings, "k", MuseChat(require_fresh=isolated,
                                                       report_sessions=tmp_path / "ledger" if isolated else None))
    with openai.DefaultHttpxClient() as http_client:
        request = http_client.build_request("POST", "http://127.0.0.1:9")
    Response = sys.modules[type(request).__module__].Response  # of the HTTP library this openai version uses
    limits = []

    def create(**options):
        limits.append(options.get("timeout"))
        if len(limits) <= lost:
            if server_error:
                raise openai.InternalServerError("Muse error: the message never showed in the chat. Try again.",
                                                 response=Response(502, request=request), body=None)
            raise openai.APITimeoutError(request=request)
        return "reply"

    monkeypatch.setattr(client._client.chat.completions, "create", create)
    if lost < calls:
        assert client._reply({"model": "m"}) == "reply" and client._usage["lost_replies"] == lost
    else:
        with pytest.raises(PolicyError,
                           match="Try again" if server_error else "time limit"):
            client._reply({"model": "m"})
    assert limits == [REPLY_SECONDS if isolated else None] * calls


@pytest.mark.parametrize("said, checked", [("", True), ("on", True), ("off", False)])
def test_muse_through_its_makers_own_api_has_no_chat_to_check(tmp_path, monkeypatch, said, checked):
    from parity.config import load_config
    from parity.orchestrator import App

    for name, value in dict(PARITY_TASK="report", PARITY_REPORT_MUSE_SESSIONS=str(tmp_path / "ledger"), PARITY_LLM_SIDECHAT=said,
                            PARITY_LLM_PROVIDER="compatible", PARITY_LLM_MODEL="muse-spark-1.3",
                            PARITY_LLM_BASE_URL="https://api.meta.ai/v1").items():
        monkeypatch.setenv(name, value)
    app = App(tmp_path, load_config(Path(__file__).resolve().parents[1] / "config" / "gitea"), lambda _: None)
    assert (app.muse_chat.report_sessions is not None) is checked
    assert app.llm_settings().sidechat is checked


def test_an_account_the_harness_looks_at_again_is_waited_for(tmp_path, monkeypatch):
    import sys

    import openai

    from parity import llm_openai
    from parity.llm_openai import MuseChat, OpenAIStyleClient

    settings = resolve_llm(FILE_DEFAULT, _muse_environment("http://127.0.0.1:9", PARITY_LLM_SIDECHAT="off"))
    client = OpenAIStyleClient(settings, "k", MuseChat(require_fresh=True, report_sessions=tmp_path / "ledger"))
    with openai.DefaultHttpxClient() as http_client:
        request = http_client.build_request("POST", "http://127.0.0.1:9")
    Response = sys.modules[type(request).__module__].Response
    answers = [502, *[503] * 12]
    monkeypatch.setattr(llm_openai.time, "sleep", lambda _: None)

    def create(**_):
        if answers:
            status = answers.pop(0)
            raise openai.InternalServerError("The account on port 8792 isn't ready, or another client holds it." if status == 503
                                             else "Muse error", response=Response(status, request=request), body=None)
        return "reply"

    monkeypatch.setattr(client._client.chat.completions, "create", create)
    assert client._reply({"model": "m"}) == "reply"
    assert client._usage["lost_replies"] == 1 and client._usage["waited_for_account_s"] == 24
    # The way the runs on GitHub talk to Muse: the account in a header, no list of chats.
    settings = resolve_llm(FILE_DEFAULT, _muse_environment("http://127.0.0.1:9", PARITY_LLM_SIDECHAT="off",
                                                           PARITY_LLM_HEADERS="x-muse-thread=new;x-muse-account=8790;x-muse-hold=a"))
    client = OpenAIStyleClient(settings, "k", MuseChat())
    assert client._client.max_retries == 0
    monkeypatch.setattr(client._client.chat.completions, "create", create)
    answers[:] = [502, *[503] * 12]
    assert client._reply({"model": "m"}) == "reply" and client._usage["waited_for_account_s"] == 24
    monkeypatch.setattr(llm_openai, "READY_WAIT_S", 0)
    answers[:] = [503] * 9
    with pytest.raises(PolicyError, match="no reply from .*HTTP 503"):
        client._reply({"model": "m"})
