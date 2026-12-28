import sys
from pathlib import Path

import pytest

from parity.errors import EnvError
from parity.llm_openai import MuseChat, OpenAIStyleClient
from parity.llm_select import resolve_llm
from parity.policy import DECISION_SCHEMA
from test_llm_clients import FILE_DEFAULT, _muse_environment, chat_reply, decision, fake_api

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


def test_v2_continuation_and_unknown_usage(monkeypatch, tmp_path):
    monkeypatch.setenv("PARITY_TASK", "pilot")
    monkeypatch.setenv("PARITY_PILOT_PROTOCOL", "v2")
    previous = tmp_path / "saved.txt"
    old = "https://muse.ai/thread/old"
    new = "https://muse.ai/thread/fresh"
    previous.write_text(old)
    lookups = iter((old, new, old))

    def respond(method, path, headers, body):
        if method == "GET" and path == "/v1/models":
            return 200, {"data": []}, {"x-muse-account": "local"}
        if method == "GET":
            return 200, {"threadUrl": next(lookups)}
        response = chat_reply(decision())
        response[1].pop("usage", None)
        return response

    with fake_api(respond) as (url, seen):
        settings = resolve_llm(FILE_DEFAULT, _muse_environment(url, PARITY_LLM_SIDECHAT="on",
                               PARITY_LLM_HEADERS="x-muse-chat=previous"))
        client = OpenAIStyleClient(settings, "k", MuseChat(previous, require_fresh=True))
        client.decide("system", "user", DECISION_SCHEMA)
        with pytest.raises(EnvError, match="isolation"):
            client.decide("system", "user", DECISION_SCHEMA)
        assert client.usage()["unknown_usage"] == 2
        assert client.usage()["transport"] == 2
    posts = [row["headers"] for row in seen if row["method"] == "POST"]
    assert [(row.get("x-muse-thread"), row.get("x-muse-chat")) for row in posts] == [
        ("new", None), (None, new)]
    assert previous.read_text() == old
