import json

from parity.android_model_context import MAX_CONTROLS, MAX_IMAGE_BYTES, MAX_XML_BYTES, describe_controls
from parity.models import Observation, UiElement
from parity.policy import DECISION_SCHEMA, DecisionContext, LLMPolicy
from test_llm_clients import chat_reply, decision, fake_api, openai_error
from parity.llm_select import resolve_llm, build_client
from parity.config import LlmConfig

PNG = b"\x89PNG\r\n\x1a\nfixture"

class Fake:
    name = "fake"
    supports_image_input = True
    def __init__(self):
        self.requests = []
    def decide(self, system, user, schema, **kwargs):
        self.requests.append((user, kwargs))
        return decision()

def ctx(hints=(), name="Save", capture=lambda: PNG, signin="", platform="android"):
    obs = Observation(platform,"fixture/.Task","fixture",
                      (UiElement(1,"button",name,bounds=(0,0,10,10)),),"")
    return DecisionContext("Save",platform,obs,[],list(hints),"",1,10,signin=signin,
                           synthetic_android_capture=capture)

def test_opt_in_policy_same_controls_and_no_image_with_or_without_memory():
    client=Fake()
    policy=LLMPolicy(client)
    for hints in ((),("Website hint",)):
        policy.next_action(ctx(hints))
        assert policy.last_exchange[0]["screenshot_bytes"] == 0
        assert "data:image" not in json.dumps(policy.last_exchange)
    a,b=client.requests
    assert a[1] == b[1] == {}
    assert a[0].split("Current actionable")[1] == b[0].split("Current actionable")[1]

def test_sensitive_setup_web_unsupported_and_oversize_never_attach():
    client=Fake()
    policy=LLMPolicy(client)
    def forbidden():
        raise AssertionError("image capture must not be called")
    for item in (ctx(capture=forbidden,signin="setup"),ctx(capture=forbidden,name="Password"),
                 ctx(capture=forbidden,platform="web"),ctx(capture=None),
                 ctx(capture=lambda: PNG + b"x"*MAX_IMAGE_BYTES)):
        policy.next_action(item)
        assert client.requests[-1][1] == {}
    client.supports_image_input=False
    policy.next_action(ctx(capture=forbidden))
    assert client.requests[-1][1] == {}

def test_xml_bounded_and_redacted():
    obs=Observation("android","fixture/.Task","fixture",
                     tuple(UiElement(i,"button","u@example.invalid short-secret "+"ü"*150,
                                     value="must-not-send",group="https://local.invalid") for i in range(1,90)),"")
    result=describe_controls(obs, lambda text:text.replace("short-secret","********"))
    assert 0 < len(result.splitlines()) <= MAX_CONTROLS
    assert len(result.encode()) <= MAX_XML_BYTES
    assert not any(secret in result for secret in ("example.invalid","short-secret","must-not-send","https://"))

def test_provider_image_opt_in_does_not_override_untrusted_capture(monkeypatch):
    from parity.llm_openai import OpenAIStyleClient
    from types import SimpleNamespace

    monkeypatch.setenv("PARITY_OPENAI_IMAGE_INPUT", "1")
    def respond(method, path, headers, body):
        assert isinstance(body["messages"][1]["content"], str)
        return chat_reply(decision())

    with fake_api(respond) as (url, seen):
        settings = SimpleNamespace(headers={}, sidechat=False, compact_repeat=False, base_url=url,
                                   provider="mock", model="test", structured="none",
                                   temperature=None, reasoning=None)
        client = OpenAIStyleClient(settings, "")
        assert not client.supports_image_input
        client.decide("system", "user", DECISION_SCHEMA, image=PNG)
        assert len(seen) == 1
        assert "data:image" not in json.dumps(seen)
        assert not client.usage().get("image_requests")


def test_driver_never_captures_wrong_package_or_sensitive_raw_tree(monkeypatch):
    from parity.drivers import android
    from types import SimpleNamespace
    observation=ctx().observation
    calls=[]
    driver=SimpleNamespace(_isolated=True,_isolation_failed=False,_package="fixture",
                           _location=lambda:"other/.Task",not_idle_reads=0,
                           _adb=SimpleNamespace(run_bytes=lambda *a,**k:calls.append(a) or PNG))
    assert android.AndroidDriver.model_screenshot(driver, observation) is None
    driver._location=lambda:observation.location
    driver._dump=lambda:'<node password="true"/>'
    monkeypatch.setattr(android,"parse_hierarchy",lambda *_:observation)
    assert android.AndroidDriver.model_screenshot(driver, observation) is None
    assert calls==[]

def test_driver_never_requests_full_display_even_if_filtered_xml_is_unchanged(monkeypatch):
    from types import SimpleNamespace
    from parity.drivers import android

    observation = ctx().observation
    for hidden_overlay in ("TYPE_INPUT_METHOD", "TYPE_ACCESSIBILITY_OVERLAY", "", "unknown"):
        calls = []
        driver = SimpleNamespace(_isolated=True, _isolation_failed=False, _package="fixture",
                                 _location=lambda: observation.location, not_idle_reads=0,
                                 _dump=lambda: f'<window type="{hidden_overlay}"/>',
                                 _adb=SimpleNamespace(run_bytes=lambda *args, **kw: calls.append(args) or PNG))
        # The semantic view may be identical: the overlay is not in the parsed tree.
        monkeypatch.setattr(android, "parse_hierarchy", lambda *_: observation)
        assert android.AndroidDriver.model_screenshot(driver, observation) is None
        assert calls == []

