import json

import pytest

from parity.journey_loop import append, save_guidance
from parity.models import Action, Observation, UiElement


@pytest.mark.parametrize("arm", ["goal", "webguide"])
def test_done_metadata_shared_actual_jsonl_journal(tmp_path, arm):
    path = tmp_path / "guidance.jsonl"
    obs = Observation("android", "", "", (), "", headings=("Synthetic inventory",),
                      messages=("Successfully saved value-private-marker",))
    action = Action("done", "finished", reason="Synthetic inventory confirms reason-private-marker")
    original = {"effect": "unchanged", "condition": arm}
    def save(name, row):
        assert name == "guidance.jsonl"
        append(path, row)
    save_guidance(save, original, action, obs, True)
    s = path.read_text(encoding="utf8")
    assert "private-marker" not in s and "Synthetic inventory" not in s
    assert "terminal_public_evidence" not in original
    assert json.loads(s)["terminal_public_evidence"] == {
        "reason_supplied": True, "visible_receipt": True, "heading_aligned": True,
        "previous_action_changed": True,
    }


def test_read_only_done_and_other_steps_are_not_rejected_or_altered():
    rows = []
    def save(name, row):
        rows.append(row)
    view = Observation("android", "", "", (), "", headings=("Current report",), messages=("Not saved",))
    done = Action("done", "finished", reason="Current report is visible")
    save_guidance(save, {}, done, view, None)
    assert rows[-1]["terminal_public_evidence"] == {
        "reason_supplied": True, "visible_receipt": False, "heading_aligned": True,
        "previous_action_changed": None,
    }
    for flags in ({"setup": True}, {"model": False}, {"blocked": True}):
        save_guidance(save, {}, done, view, None, **flags)
        assert rows[-1] == {}
    save_guidance(save, {}, Action("wait", "hold"), view, None)
    assert rows[-1] == {}
    private = Observation("android", "", "", (UiElement(1, "password", "Password", actions=("type",)),), "")
    save_guidance(save, {}, done, private, None)
    assert rows[-1] == {}
