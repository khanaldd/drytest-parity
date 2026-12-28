import pytest

from parity.compare import (
    ENV_MISMATCH,
    PARITY_OK,
    REFERENCE_INVALID,
    STATE_MISMATCH,
    TARGET_CRASHED,
    TARGET_ERROR,
    TARGET_INCOMPLETE,
    compare,
)
from parity.config import Expectation, ProbeSpec
from parity.errors import ConfigError
from parity.models import COMPLETED, CRASHED, ENV_ERROR, GAVE_UP, STEP_LIMIT, RunRecord
from parity.state import check_expectations, diff_states, dig, normalize

REPO = ProbeSpec(name="repo", path="/r", keep=("name", "description", "owner.login"), sort_by=None)
ISSUES = ProbeSpec(name="issues", path="/i", keep=("number", "title"), sort_by="number")


def test_normalize_keeps_only_listed_fields():
    raw = {"id": 7, "name": "demo", "description": "x", "updated_at": "today", "owner": {"login": "tester", "id": 1}}
    assert normalize(raw, REPO) == {"name": "demo", "description": "x", "owner.login": "tester"}


def test_normalize_missing_field_becomes_none():
    assert normalize({"name": "demo"}, REPO) == {"name": "demo", "description": None, "owner.login": None}


def test_normalize_sorts_lists():
    raw = [{"number": 2, "title": "b", "id": 9}, {"number": 1, "title": "a", "id": 8}]
    assert normalize(raw, ISSUES) == [{"number": 1, "title": "a"}, {"number": 2, "title": "b"}]


def test_dig():
    data = {"a": [{"b": 1}, {"b": 2}]}
    assert dig(data, "a.1.b") == 2
    assert dig(data, "a.0") == {"b": 1}
    for missing in ("a.5.b", "a.x", "z", "a.0.b.c"):
        assert dig(data, missing) is not dig(data, "a.0.b")
        assert not isinstance(dig(data, missing), (int, dict, list))


def state(description="hello", issues=1, status=200):
    return {
        "repo": {"status": status, "data": {"name": "demo", "description": description} if status == 200 else None},
        "issues": {"status": 200, "data": [{"number": n, "title": f"t{n}"} for n in range(1, issues + 1)]},
    }


def test_diff_states_equal():
    assert diff_states(state(), state()) == []


def test_diff_states_reports_value_length_and_status_differences():
    found = {(d.label, d.path): (d.reference, d.target) for d in diff_states(state("hello", 2), state("", 1))}
    assert found == {("repo", "data.description"): ("hello", ""), ("issues", "data.length"): (2, 1)}
    missing = diff_states(state(), state(status=404))
    assert {(d.label, d.path) for d in missing} == {("repo", "status"), ("repo", "data")}


def test_diff_states_distinguishes_types():
    a = {"p": {"status": 200, "data": {"count": 1}}}
    b = {"p": {"status": 200, "data": {"count": "1"}}}
    assert len(diff_states(a, b)) == 1
    c = {"p": {"status": 200, "data": {"flag": True}}}
    d = {"p": {"status": 200, "data": {"flag": 1}}}
    assert len(diff_states(c, d)) == 1


def test_diff_states_missing_probe():
    assert [d.label for d in diff_states(state(), {"repo": state()["repo"]})] == ["issues"]


def test_check_expectations():
    expectations = (
        Expectation("repo", "description", "{desc}"),
        Expectation("issues", "0.title", "t1"),
    )
    assert check_expectations(expectations, state(), {"desc": "hello"}, "j") == []
    failures = check_expectations(expectations, state("other"), {"desc": "hello"}, "j")
    assert failures == ["repo.description: expected 'hello', found 'other'"]
    assert check_expectations((Expectation("issues", "5.title", "x"),), state(), {}, "j") == [
        "issues.5.title: not present in the stored data"
    ]
    assert check_expectations(expectations[:1], state(status=404), {"desc": "hello"}, "j") == [
        "repo: the server answered 404, expected 200"
    ]
    with pytest.raises(ConfigError, match="was not captured"):
        check_expectations((Expectation("nope", "x", "y"),), state(), {}, "j")


def test_check_expectations_reach_a_kept_dotted_field():
    # keep = ["milestone.title"] stores the value under the dotted name, as normalize does.
    spec = ProbeSpec(name="issue_meta", path="/x", keep=("number", "milestone.title"), sort_by="number")
    data = normalize([{"number": 2, "milestone": {"title": "v2.0"}}, {"number": 1, "milestone": None}], spec)
    assert data == [{"number": 1, "milestone.title": None}, {"number": 2, "milestone.title": "v2.0"}]
    stored = {"issue_meta": {"status": 200, "data": data}}
    assert check_expectations((Expectation("issue_meta", "1.milestone.title", "v2.0"),), stored, {}, "j") == []
    assert check_expectations((Expectation("issue_meta", "1.milestone.title", "v3"),), stored, {}, "j") == [
        "issue_meta.1.milestone.title: expected 'v3', found 'v2.0'"
    ]
    assert check_expectations((Expectation("issue_meta", "1.milestone.due", "x"),), stored, {}, "j") == [
        "issue_meta.1.milestone.due: not present in the stored data"
    ]
    # A nested reply (not reduced by keep) is still reached the usual way.
    nested = {"repo": {"status": 200, "data": {"owner": {"login": "tester"}}}}
    assert check_expectations((Expectation("repo", "owner.login", "tester"),), nested, {}, "j") == []


# ----- compare -----

BEFORE = state("", 1)
AFTER = state("hello", 2)


def record(status=COMPLETED, before=BEFORE, after=AFTER, platform="android", message="", crash=None):
    return RunRecord(journey_id="j", platform=platform, goal="g", params={}, policy="p", status=status,
                     message=message, state_before=before, state_after=after, crash=crash)


REFERENCE = record(platform="web")


def test_no_reference_or_failed_reference_is_inconclusive():
    assert compare("j", None, record()).kind == REFERENCE_INVALID
    assert compare("j", record(status=STEP_LIMIT, platform="web"), record()).kind == REFERENCE_INVALID


def test_missing_or_broken_target_run():
    assert compare("j", REFERENCE, None).kind == TARGET_ERROR
    assert compare("j", REFERENCE, record(status=ENV_ERROR, message="no device")).kind == TARGET_ERROR


def test_crash_wins_over_everything_else():
    verdict = compare("j", REFERENCE, record(status=CRASHED, crash="FATAL EXCEPTION"))
    assert verdict.kind == TARGET_CRASHED
    assert verdict.notes == ["FATAL EXCEPTION"]


def test_different_starting_state_cannot_be_compared():
    verdict = compare("j", REFERENCE, record(before=state("already changed", 1)))
    assert verdict.kind == ENV_MISMATCH
    assert verdict.differences


def test_same_data_is_parity_ok():
    assert compare("j", REFERENCE, record()).kind == PARITY_OK


def test_done_claim_with_different_data_is_a_state_mismatch():
    verdict = compare("j", REFERENCE, record(after=state("typo", 2)))
    assert verdict.kind == STATE_MISMATCH
    assert [(d.label, d.path) for d in verdict.differences] == [("repo", "data.description")]


def test_false_done_with_no_change_is_a_state_mismatch():
    assert compare("j", REFERENCE, record(after=BEFORE)).kind == STATE_MISMATCH


def test_unfinished_target_is_incomplete_and_lists_what_is_missing():
    verdict = compare("j", REFERENCE, record(status=GAVE_UP, after=BEFORE, message="no button"))
    assert verdict.kind == TARGET_INCOMPLETE
    assert "no button" in verdict.summary
    assert verdict.differences


def test_data_decides_even_when_the_agent_did_not_say_done():
    verdict = compare("j", REFERENCE, record(status=STEP_LIMIT, message="ran out of steps"))
    assert verdict.kind == PARITY_OK
    assert any("step_limit" in note for note in verdict.notes)


def test_journey_without_data_effect_falls_back_to_completion():
    reference = record(platform="web", after=BEFORE)
    assert compare("j", reference, record(after=BEFORE)).kind == PARITY_OK
    verdict = compare("j", reference, record(status=GAVE_UP, after=BEFORE))
    assert verdict.kind == TARGET_INCOMPLETE
    assert any("did not change the probed data" in note for note in verdict.notes)
