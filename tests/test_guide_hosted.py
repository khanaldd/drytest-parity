"""The app-friendly memory (guide.py), hosted services (GitHub), hidden values and the mailbox."""

import dataclasses
import json
import shutil
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

import pytest
from helpers import FakeDriver
from test_android import PKG, FakeAdb, driver_with

from parity.config import ApiCall, Limits, MailConfig, load_config
from parity.errors import ActionError, ConfigError, EnvError
from parity.fixtures import check_delete, run_calls
from parity.guide import (
    Guide,
    GuideInput,
    derive_guide,
    describe_changes,
    fill,
    resolve_memory_level,
    templatize,
)
from parity.loop import run_steps
from parity.mailbox import Mailbox, MailboxSettings, find_code
from parity.memory import MemoryStore
from parity.models import COMPLETED, POLICY_ERROR, RunRecord, StepRecord
from parity.orchestrator import App, memory_log_lines
from parity.policy import ScriptedPolicy
from parity.secretvalues import SecretValues
from parity.state import mask_run_tag

# A test-only example of a "hosted" site (a real website with an API): tests/data/github. It is not a site the tool tests.
GITHUB = Path(__file__).resolve().parents[1] / "tests" / "data" / "github"
GITEA = Path(__file__).resolve().parents[1] / "config" / "gitea"
TAG = "3f9a01c2"
OTHER_TAG = "77b0e4d1"


# ----- templates -----


def test_templatize_replaces_longest_values_first_and_keeps_literal_braces():
    values = {"repo": f"parity-notes-{TAG}", "run_tag": TAG, "desc": "A {braced} text"}
    text = f"Type parity-notes-{TAG} and A {{braced}} text, with {{literal}} braces"
    template = templatize(text, values)
    assert template == "Type {repo} and {desc}, with {{literal}} braces"
    filled = fill(template, {"repo": f"parity-notes-{OTHER_TAG}", "desc": "A {braced} text"}, "t")
    assert filled == f"Type parity-notes-{OTHER_TAG} and A {{braced}} text, with {{literal}} braces"


def test_templatize_prefers_the_first_name_and_ignores_short_values():
    assert templatize("owner tester", {"owner": "tester", "username": "tester"}) == "owner {owner}"
    assert templatize("issue 1", {"number": "1"}) == "issue 1"


def test_fill_rejects_lone_braces_and_unknown_names():
    with pytest.raises(ConfigError, match="single"):
        fill("a { b", {}, "t")
    with pytest.raises(ConfigError, match="no value for {missing}"):
        fill("{missing}", {}, "t")


# ----- the stored result in words -----


def test_describe_changes_names_new_changed_and_vanished_data():
    before = {
        "issues": {"status": 200, "data": [{"number": 1, "title": "Seed", "state": "open", "comments": 0}]},
        "repo": {"status": 404, "data": None},
        "starred": {"status": 204, "data": None},
    }
    after = {
        "issues": {"status": 200, "data": [{"number": 1, "title": "Seed", "state": "closed", "comments": 0},
                                           {"number": 2, "title": "New", "state": "open", "comments": 0}]},
        "repo": {"status": 200, "data": {"name": "x", "private": True}},
        "starred": {"status": 404, "data": None},
    }
    assert describe_changes(before, after) == [
        'issues: the entry with number=1: state changed from "open" to "closed"',
        'issues: a new entry: number=2, title="New", state="open", comments=0',
        'repo: now present: name="x", private=true',
        "starred: no longer present",
    ]
    assert describe_changes(before, before) == []


# ----- the guide -----


def web_run() -> RunRecord:
    title = f"Bug in parity-{TAG}"
    steps = [
        StepRecord(1, "Open the issues", {"type": "click", "element": 2}, {"role": "link", "name": "Issues 1"},
                   "/r", True),
        StepRecord(2, "Scroll to the button", {"type": "scroll", "direction": "down"}, None, "/r/issues", True),
        StepRecord(3, "Start a new issue", {"type": "click", "element": 5}, {"role": "link", "name": "New issue"},
                   "/r/issues", True),
        StepRecord(4, "Click the title box", {"type": "click", "element": 7}, {"role": "textbox", "name": "Title"},
                   "/r/issues/new", False),
        StepRecord(5, "Enter the title", {"type": "type", "element": 7, "text": "Draft"},
                   {"role": "textbox", "name": "Title"}, "/r/issues/new", True),
        StepRecord(6, "Enter the title", {"type": "type", "element": 7, "text": title},
                   {"role": "textbox", "name": "Title"}, "/r/issues/new", True),
        StepRecord(7, "Press the hidden button", {"type": "click", "element": 9}, {"role": "button", "name": "X"},
                   "/r/issues/new", False, "covered"),
        StepRecord(8, "Submit the new issue", {"type": "click", "element": 8}, {"role": "button", "name": "Create"},
                   "/r/issues/new", False, "covered"),
        StepRecord(9, "Submit the new issue", {"type": "click", "element": 8}, {"role": "button", "name": "Create"},
                   "/r/issues/new", True),
        StepRecord(10, "Finish", {"type": "done", "reason": "created"}, None, "/r/issues/2"),
    ]
    return RunRecord(
        journey_id="create-issue", platform="web", goal="g",
        params={"title": title, "sandbox": f"parity-{TAG}"}, policy="llm", status=COMPLETED, steps=steps,
        state_before={"issues": {"status": 200, "data": [{"number": 1, "title": "Seed"}]}},
        # Stored data has the run's tag replaced by {run_tag} (mask_run_tag).
        state_after={"issues": {"status": 200, "data": [{"number": 1, "title": "Seed"},
                                                        {"number": 2, "title": "Bug in parity-{run_tag}"}]}},
        run_tag=TAG,
    )


def test_a_field_label_on_two_pages_keeps_both_values_with_their_pages():
    # milestone-issue: the milestone form and the issue form both have "Title" and "Description".
    def typed(index: int, label: str, text: str, page: str) -> StepRecord:
        return StepRecord(index, f"Enter {label} {text}", {"type": "type", "element": 1, "text": text},
                          {"role": "textbox", "name": label}, page, True)

    record = RunRecord(
        journey_id="milestone-issue", platform="web", goal="g",
        params={"milestone": "v2.0", "mdesc": "Second major version", "title": "Prepare notes"}, policy="llm",
        status=COMPLETED, state_before={}, state_after={},
        steps=[
            typed(1, "Title", "v2.0", "/demo/milestones/new"),
            typed(2, "Description", "Second major version", "/demo/milestones/new"),
            typed(3, "Title", "Prepare notes", "/demo/issues/new"),
            typed(4, "Leave a comment", "Collect the changes.", "/demo/issues/new"),
            StepRecord(5, "Finish", {"type": "done", "reason": "made"}, None, "/demo/issues/2"),
        ],
    )
    guide = derive_guide(record)
    assert guide.inputs == [
        GuideInput(field="Title (on /demo/milestones/new)", value="{milestone}", kind="type"),
        GuideInput(field="Description", value="{mdesc}", kind="type"),  # one page only: no page named
        GuideInput(field="Title (on /demo/issues/new)", value="{title}", kind="type"),
        GuideInput(field="Leave a comment", value="Collect the changes.", kind="type"),
    ]


def test_guide_keeps_what_carries_over_to_an_app():
    guide = derive_guide(web_run())
    assert guide.result == ['issues: a new entry: number=2, title="{title}"']
    assert guide.inputs == [GuideInput(field="Title", value="{title}", kind="type")]  # the last value typed wins
    # No scroll, no website control names, no repeats, no failed or ineffective steps.
    assert guide.plan == ["Open the issues", "Start a new issue", "Enter the title", "Submit the new issue"]
    # "Submit the new issue" failed once but then worked, so it is not something to avoid.
    assert guide.avoid == [
        "Click the title box (on the website this step had no visible effect)",
        "Press the hidden button (on the website this step failed)",
    ]
    assert guide.raw[0] == 'Open the issues [click on link "Issues 1"]'
    assert 'Enter the title [type "{title}" on textbox "Title"]' in guide.raw
    assert all("hidden button" not in step for step in guide.raw)


def test_guide_is_filled_with_the_target_runs_own_values_at_each_level():
    guide = derive_guide(web_run())
    variables = {"title": f"Bug in parity-{OTHER_TAG}", "sandbox": f"parity-{OTHER_TAG}", "run_tag": OTHER_TAG}
    oracle = guide.prompt_lines("oracle", variables)
    assert oracle == [
        "REFERENCE FROM THE WEBSITE (the same journey, completed on the website of this service)",
        "Stored result when the journey is done:",
        f'- issues: a new entry: number=2, title="Bug in parity-{OTHER_TAG}"',
        "Values entered (use them exactly):",
        f'- Title: "Bug in parity-{OTHER_TAG}"',
        "Steps on the website (this app's screens and labels may differ; find the equivalent here):",
        "1. Open the issues",
        "2. Start a new issue",
        "3. Enter the title",
        "4. Submit the new issue",
        "Pages the website passed, in order (this app has its own screens; the order of places is the hint):",
        "  /r -> /r/issues -> /r/issues/new -> /r/issues/<id>",
        "How the website showed that the task was done: created",
        "Avoid (these did not help on the website):",
        "- Click the title box (on the website this step had no visible effect)",
        "- Press the hidden button (on the website this step failed)",
    ]
    # The stored result is what the comparison checks, so the agent is not given it by default.
    full = guide.prompt_lines("full", variables)
    assert full == oracle[:1] + oracle[3:]
    assert all("Stored result" not in line for line in full)
    assert guide.prompt_lines("plan", variables) == full[:-3]
    raw = guide.prompt_lines("raw", variables)
    assert raw[:2] == ["REFERENCE STEPS (from the web version)", '1. Open the issues [click on link "Issues 1"]']
    assert any(f"Bug in parity-{OTHER_TAG}" in line for line in raw)
    assert guide.prompt_lines("none", variables) == []
    assert Guide().prompt_lines("full", variables) == []


def test_memory_level_comes_from_the_flag_then_the_environment():
    assert resolve_memory_level(None, {}) == "full"
    assert resolve_memory_level(None, {"PARITY_MEMORY": "Plan"}) == "plan"
    assert resolve_memory_level("raw", {"PARITY_MEMORY": "plan"}) == "raw"
    with pytest.raises(ConfigError, match="memory level"):
        resolve_memory_level("everything", {})


# ----- the memory file -----


def test_memory_file_holds_guide_and_record_and_a_readable_view(tmp_path):
    store = MemoryStore(tmp_path / "memory")
    run, guide = web_run(), derive_guide(web_run())
    path = store.save_reference(run, guide)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert list(data) == ["format", "guide", "record"]  # the guide first, for people reading the file
    assert store.load_reference("create-issue") == run
    assert store.load_guide("create-issue") == guide
    view = path.with_suffix(".txt").read_text(encoding="utf-8")
    assert f'- Title: "Bug in parity-{TAG}"' in view


def test_a_guide_corrected_by_hand_is_used(tmp_path):
    store = MemoryStore(tmp_path / "memory")
    path = store.save_reference(web_run(), derive_guide(web_run()))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["guide"]["plan"] = ["Tap the + button on the issue list"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert store.load_guide("create-issue").plan == ["Tap the + button on the issue list"]
    data["guide"]["inputs"] = [{"field": "Title"}]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ConfigError, match="guide in"):
        store.load_guide("create-issue")


def test_older_memory_files_still_load_and_get_a_derived_guide(tmp_path):
    store = MemoryStore(tmp_path / "memory")
    store.path("create-issue").parent.mkdir(parents=True)
    store.path("create-issue").write_text(json.dumps(web_run().to_dict()), encoding="utf-8")
    assert store.load_reference("create-issue") == web_run()
    assert store.load_guide("create-issue") == derive_guide(web_run())
    store.path("create-issue").write_text(json.dumps({"format": 3, "guide": None, "record": {}}), encoding="utf-8")
    with pytest.raises(ConfigError, match="is damaged"):
        store.load_reference("create-issue")


# ----- GitHub configuration -----


def test_github_configuration_loads():
    config = load_config(GITHUB)
    service = config.service
    assert service.server.hosted
    assert (service.server.url, service.server.api_base) == ("https://github.com", "https://api.github.com")
    assert [j.id for j in config.journeys] == ["create-repo", "create-issue", "comment-issue", "close-issue",
                                               "label-issue"]
    assert [call.method for call in service.prepare] == ["POST", "POST"]
    assert [call.method for call in service.cleanup] == ["DELETE"]
    assert service.cleanup[0].ok == (200, 201, 202, 204, 404)  # already gone is fine for a cleanup
    assert config.journey("create-repo").cleanup[0].path == "/repos/{owner}/{repo}"
    assert service.android.open_links and service.android.reset == "none"
    assert ("X-GitHub-Api-Version", "2022-11-28") in service.api.headers
    assert service.mail is not None and service.mail.from_contains == "github.com"
    assert service.account.password == ""  # never in the file


def _github_copy(tmp_path: Path, filename: str, old: str, new: str) -> Path:
    target = tmp_path / "cfg"
    shutil.copytree(GITHUB, target)
    path = target / filename
    text = path.read_text(encoding="utf-8")
    assert old in text, f"test setup: {old!r} not found in {filename}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return target


@pytest.mark.parametrize(
    "filename, old, new, fragment",
    [
        ("service.toml", 'username = "CHANGE-ME"', 'username = "CHANGE-ME"\npassword = "x"', "unknown key"),
        ("service.toml", 'path = "/repos/{owner}/{sandbox}"', 'path = "/repos/{owner}/demo"',
         "a DELETE path must name what this run created"),
        ("service.toml", 'method = "DELETE"', 'method = "REMOVE"', "method must be one of"),
        ("service.toml", 'reset = "none"', 'reset = "snapshot"', "cannot be reset with an emulator snapshot"),
        ("service.toml", r"code_pattern = '\b(\d{6})\b'", r"code_pattern = '\b\d{6}\b'", "exactly one"),
        ("service.toml", 'sandbox = "parity-{run_tag}"', 'owner = "x"\nsandbox = "parity-{run_tag}"',
         "built-in placeholder"),
        ("service.toml", 'token_env = "PARITY_GITHUB_TOKEN"', 'token_env = "github token"',
         "not an environment variable name"),
        ("service.toml", 'auth_value = "Bearer {token}"', 'auth_value = "Bearer"', "must contain"),
        ("journeys.toml", '{ method = "DELETE", path = "/repos/{owner}/{repo}" }',
         '{ method = "DELETE", path = "/repos/{owner}/{desc}" }', "a DELETE path must name what this run created"),
        ("journeys.toml", 'repo = "parity-notes-{run_tag}"', 'sandbox = "x"\nrepo = "parity-notes-{run_tag}"',
         "already defined in \\[variables\\]"),
    ],
)
def test_github_configuration_mistakes_are_rejected(tmp_path, filename, old, new, fragment):
    with pytest.raises(ConfigError, match=fragment):
        load_config(_github_copy(tmp_path, filename, old, new))


def test_a_local_server_takes_no_prepare_or_cleanup_calls(tmp_path):
    target = tmp_path / "cfg"
    shutil.copytree(GITEA, target)
    path = target / "service.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('name = "gitea"', 'name = "gitea"\n\n[[prepare]]\nmethod = "GET"\npath = "/x"\n', 1),
                    encoding="utf-8")
    with pytest.raises(ConfigError, match="are for hosted services"):
        load_config(target)


# ----- prepare and cleanup calls -----


def fake_http(answers):
    calls = []

    def http(method, url, headers, body):
        calls.append((method, url, body))
        return answers.pop(0)

    return http, calls


def _calls(calls, **kwargs):
    defaults = {"base_url": "https://api.example", "headers": {}, "variables": {"owner": "tester",
                "sandbox": f"parity-{TAG}"}, "run_tag": TAG, "what": "prepare", "log": lambda _m: None}
    defaults.update(kwargs)
    return run_calls(calls, **defaults)


def test_prepare_fills_placeholders_and_waits_for_a_new_repository():
    http, sent = fake_http([(201, {}), (404, None), (201, {})])
    pauses: list[float] = []
    _calls((ApiCall("POST", "/user/repos", {"name": "{sandbox}", "private": True}, (201,)),
            ApiCall("POST", "/repos/{owner}/{sandbox}/issues", {"title": "Seed"}, (201,))),
           http=http, sleep=pauses.append)
    assert sent == [
        ("POST", "https://api.example/user/repos", {"name": f"parity-{TAG}", "private": True}),
        ("POST", f"https://api.example/repos/tester/parity-{TAG}/issues", {"title": "Seed"}),
        ("POST", f"https://api.example/repos/tester/parity-{TAG}/issues", {"title": "Seed"}),
    ]
    assert pauses == [2.0]


def test_a_delete_without_the_run_tag_is_never_sent():
    http, sent = fake_http([(204, None)])
    with pytest.raises(EnvError, match="refused DELETE /repos/tester/demo"):
        _calls((ApiCall("DELETE", "/repos/{owner}/{name}", None, (204,)),),
               variables={"owner": "tester", "name": "demo"}, http=http)
    assert sent == []
    with pytest.raises(EnvError, match="refused"):
        check_delete("DELETE", "/repos/tester/parity-x", "", "w")
    check_delete("GET", "/repos/tester/demo", "", "w")  # only DELETE is limited


def test_cleanup_tries_every_call_and_reports_all_failures():
    http, sent = fake_http([(500, {"message": "boom"}), (204, None)])
    calls = (ApiCall("DELETE", "/repos/{owner}/{sandbox}", None, (204, 404)),
             ApiCall("DELETE", "/repos/{owner}/{sandbox}-2", None, (204, 404)))
    with pytest.raises(EnvError, match="HTTP 500"):
        _calls(calls, http=http, what="cleanup", keep_going=True)
    assert len(sent) == 2


def test_path_values_are_url_encoded():
    http, sent = fake_http([(200, {})])
    _calls((ApiCall("GET", "/users/{owner}", None, (200,)),), variables={"owner": "a b/c"}, http=http)
    assert sent[0][1] == "https://api.example/users/a%20b%2Fc"


def test_the_run_tag_is_masked_everywhere_in_stored_data():
    data = {"a": [f"parity-{TAG}", 1, None], "b": {"c": f"x{TAG}y"}}
    assert mask_run_tag(data, TAG) == {"a": ["parity-{run_tag}", 1, None], "b": {"c": "x{run_tag}y"}}
    assert mask_run_tag(data, "") is data


# ----- values the LLM never sees -----


def test_secret_markers_are_filled_and_reported_for_redaction():
    seen: list[str] = []
    values = SecretValues({"password": lambda: "s3cret-pw", "empty": lambda: ""}, seen.append)
    assert values.fill("<<password>>!") == "s3cret-pw!"
    assert seen == ["s3cret-pw"]
    assert values.fill("no markers") == "no markers"
    with pytest.raises(ActionError, match="<<pin>> is not a value"):
        values.fill("<<pin>>")
    with pytest.raises(ActionError, match="has no value"):
        values.fill("<<empty>>")


def test_the_loop_types_the_real_value_but_records_the_marker():
    driver = FakeDriver()
    policy = ScriptedPolicy([{"action": "type", "target": "Title", "text": "<<password>>"},
                             {"action": "click", "target": "Save"}])
    result = run_steps(driver=driver, policy=policy, goal="g", hints=[], limits=Limits(6, 3, 0),
                       log=lambda _line: None,
                       fill=SecretValues({"password": lambda: "s3cret-pw"}, lambda _v: None).fill)
    assert result.status == COMPLETED
    assert driver.title == "s3cret-pw"
    assert result.steps[0].action["text"] == "<<password>>"
    assert "s3cret-pw" not in json.dumps([step.describe() for step in result.steps])


def test_an_unknown_marker_fails_the_step_not_the_run():
    policy = ScriptedPolicy([{"action": "type", "target": "Title", "text": "<<pin>>"}])
    result = run_steps(driver=FakeDriver(), policy=policy, goal="g", hints=[], limits=Limits(6, 3, 0),
                       log=lambda _line: None, fill=SecretValues({}, lambda _v: None).fill)
    assert result.steps[0].error and "is not a value" in result.steps[0].error
    assert result.status == POLICY_ERROR  # the scripted policy stops at a failed step


# ----- the mailbox -----

MAIL = MailConfig(from_contains="github.com", subject_contains="verify", code_pattern=r"\b(\d{6})\b", wait_s=30)
NOW = datetime(2026, 11, 14, 12, 0, tzinfo=UTC)


def message(sender: str, subject: str, body: str, sent: datetime, *, html: bool = False) -> EmailMessage:
    mail = EmailMessage()
    mail["From"] = sender
    mail["Subject"] = subject
    mail["Date"] = format_datetime(sent)
    mail["Message-ID"] = f"<{subject.replace(' ', '-')}-{int(sent.timestamp())}@example.org>"
    if html:
        mail.set_content(body, subtype="html")
    else:
        mail.set_content(body)
    return mail


def test_find_code_takes_the_newest_matching_message_sent_after_the_start():
    old = message("GitHub <noreply@github.com>", "[GitHub] Please verify your device", "Verification code: 111111",
                  NOW - timedelta(hours=2))
    stranger = message("Someone <x@example.org>", "verify", "code 222222", NOW + timedelta(seconds=10))
    good = message("GitHub <noreply@github.com>", "[GitHub] Please verify your device", "Verification code: 333333",
                   NOW + timedelta(seconds=20))
    found = find_code([old, stranger, good], MAIL, NOW, set())
    assert found is not None and found[0] == "333333"
    assert find_code([old, stranger, good], MAIL, NOW, {found[1]}) is None  # a code is used once


def test_find_code_reads_html_only_messages():
    mail = message("GitHub <noreply@github.com>", "Please verify", "<p>Your code is <b>444555</b></p>",
                   NOW + timedelta(seconds=5), html=True)
    assert find_code([mail], MAIL, NOW, set())[0] == "444555"


def test_mailbox_settings_come_from_the_environment():
    with pytest.raises(EnvError, match="PARITY_MAIL_HOST, PARITY_MAIL_USER, PARITY_MAIL_PASSWORD"):
        MailboxSettings.from_env({})
    base = {"PARITY_MAIL_HOST": "mail.example.org", "PARITY_MAIL_USER": "u", "PARITY_MAIL_PASSWORD": "p"}
    settings = MailboxSettings.from_env(base)
    assert (settings.port, settings.security, settings.folder) == (993, "ssl", "INBOX")
    assert MailboxSettings.from_env({**base, "PARITY_MAIL_SECURITY": "starttls"}).port == 143
    with pytest.raises(EnvError, match="unencrypted"):
        MailboxSettings.from_env({**base, "PARITY_MAIL_SECURITY": "none"})
    assert MailboxSettings.from_env({**base, "PARITY_MAIL_HOST": "127.0.0.1", "PARITY_MAIL_SECURITY": "none"}).port == 143


class FakeImap:
    def __init__(self, messages):
        self.raw = [bytes(m) for m in messages]

    def login(self, _user, _password):
        return "OK", []

    def select(self, _folder, readonly=True):
        return "OK", [b"1"]

    def uid(self, command, *args):
        if command == "SEARCH":
            return "OK", [b" ".join(str(number + 1).encode() for number in range(len(self.raw)))]
        return "OK", [(b"1 (BODY[]", self.raw[int(args[0]) - 1]), b")"]

    def logout(self):
        return "BYE", []


def test_mailbox_returns_a_code_once_then_gives_up_after_the_wait():
    settings = MailboxSettings("mail.example.org", 993, "ssl", "u", "p", "INBOX")
    mail = message("GitHub <noreply@github.com>", "Please verify", "code 123456", NOW + timedelta(seconds=3))
    ticks = iter([0.0, 0.0, 0.0, 100.0])
    box = Mailbox(settings, MAIL, connect=lambda _s: FakeImap([mail]), sleep=lambda _s: None, clock=lambda: next(ticks))
    assert box.wait_for_code(NOW) == "123456"
    with pytest.raises(ActionError, match="no message from 'github.com'"):
        box.wait_for_code(NOW)


# ----- the App for a hosted service -----


@pytest.fixture
def github_app(tmp_path, monkeypatch):
    monkeypatch.setenv("PARITY_GITHUB_TOKEN", "ghp-test-token-123")
    return App(tmp_path, load_config(GITHUB), lambda _line: None)


def test_hosted_variables_never_contain_the_password_or_the_token(github_app):
    variables = github_app.variables({"repo": "parity-notes-{run_tag}"}, run_tag=TAG)
    assert "password" not in variables and "token" not in variables
    assert variables["sandbox"] == f"parity-{TAG}"
    assert variables["repo"] == f"parity-notes-{TAG}"
    assert variables["owner"] == "CHANGE-ME"


def test_hosted_token_and_password_come_from_the_environment_and_are_blanked(github_app, monkeypatch):
    assert github_app.token() == "ghp-test-token-123"
    assert github_app.redact("x ghp-test-token-123 y") == "x ******** y"
    with pytest.raises(EnvError, match="PARITY_GITHUB_PASSWORD"):
        github_app.password()
    monkeypatch.setenv("PARITY_GITHUB_PASSWORD", "pw-from-env")
    assert github_app.password() == "pw-from-env"
    assert "pw-from-env" not in github_app.redact("pw-from-env")
    monkeypatch.delenv("PARITY_GITHUB_TOKEN")
    with pytest.raises(EnvError, match="PARITY_GITHUB_TOKEN"):
        github_app.token()


def test_hosted_android_setup_must_be_for_the_same_account(github_app):
    github_app.android_state.parent.mkdir(parents=True)
    github_app.android_state.write_text(json.dumps({"account": "someone-else"}), encoding="utf-8")
    with pytest.raises(EnvError, match="another account"):
        github_app.check_android_setup()
    github_app.android_state.write_text(json.dumps({"account": "CHANGE-ME"}), encoding="utf-8")
    github_app.check_android_setup()


def test_hosted_app_opens_journey_pages_as_links_and_orders_fixture_calls(github_app):
    assert github_app.make_driver("android", "/CHANGE-ME/parity-x/issues")._start_url == \
        "https://github.com/CHANGE-ME/parity-x/issues"
    assert github_app.make_driver("android", "/")._start_url == ""
    assert github_app.make_driver("android", "/CHANGE-ME/parity-x", for_setup=True)._start_url == ""
    journey = github_app.config.journey("create-repo")
    assert [c.path for c in github_app.fixture_calls(journey, "prepare")] == \
        ["/user/repos", "/repos/{owner}/{sandbox}/issues"]
    assert [c.path for c in github_app.fixture_calls(journey, "cleanup")] == \
        ["/repos/{owner}/{repo}", "/repos/{owner}/{sandbox}"]
    github_app.server.restore()  # nothing to restore on a hosted service


def test_manual_setup_is_refused_as_a_journey_policy(github_app):
    with pytest.raises(ConfigError, match="only for setup"):
        github_app.make_policy("manual", "create-repo", "web", {})


# ----- opening a link in the app -----


def test_android_opens_the_start_page_as_a_link_instead_of_the_launcher():
    fake = FakeAdb(replies={"getprop sys.boot_completed": "1", "am start -W": "Starting: Intent\nStatus: ok\n"})
    driver_with(fake, reset="none", start_url="https://github.com/o/r/issues").open()
    commands = fake.shell_commands()
    assert (f"am start -W -a android.intent.action.VIEW -d 'https://github.com/o/r/issues' -p {PKG}"
            in commands)
    assert not any(command.startswith("monkey") for command in commands)


def test_an_app_that_takes_no_local_address_is_opened_by_its_own_link(github_app):
    """WooCommerce asks WordPress.com about every address typed by hand and refuses a local one; its own link takes it (2026-12-24)."""
    link = "shop://app-login?siteUrl={server}&username={username}"
    android = dataclasses.replace(github_app.service.android, open_links=False, start_link=link, host="10.0.2.2:12700")
    github_app.service = dataclasses.replace(github_app.service, android=android)
    url = github_app.make_driver("android", "/")._start_url
    assert url == "shop://app-login?siteUrl=http%3A%2F%2F10.0.2.2%3A12700&username=" + github_app.service.account.username
    assert github_app.make_driver("android", "/", for_setup=True)._start_url == ""
    fake = FakeAdb(replies={"getprop sys.boot_completed": "1", "am start -W": "Starting: Intent\nStatus: ok\n"})
    driver_with(fake, reset="none", start_url=url).open()
    assert f"am start -W -a android.intent.action.VIEW -d '{url}' -p {PKG}" in fake.shell_commands()


@pytest.mark.parametrize("link", ["https://shop.example/login", "file:///sdcard/x", "intent://x#Intent;end", "shop://login?p={password}",
                                  "shop://a b", "login"])
def test_only_a_link_of_the_apps_own_scheme_opens_it(tmp_path, link):
    source = Path(__file__).parent / "data" / "github"
    shutil.copytree(source, tmp_path / "github")
    file = tmp_path / "github" / "service.toml"
    file.write_text(file.read_text(encoding="utf-8").replace("open_links = true", f"start_link = '{link}'"), encoding="utf-8")
    with pytest.raises(ConfigError, match="start_link"):
        load_config(tmp_path / "github")


@pytest.mark.parametrize("path, ok", [("/wp-admin/", True), ("wp-admin", False), ("//other.example", False), ("/a?user=tester", False)])
def test_a_website_can_open_at_its_sign_in(tmp_path, path, ok):
    """WordPress's front page may have no link to its sign-in (wordpress-18123, 2026-12-24)."""
    source = Path(__file__).parent / "data" / "github"
    shutil.copytree(source, tmp_path / "github")
    file = tmp_path / "github" / "service.toml"
    text = file.read_text(encoding="utf-8")
    assert load_config(tmp_path / "github").service.web.start_path == "/"
    file.write_text(text.replace("[web]", f"[web]\nstart_path = '{path}'", 1), encoding="utf-8")
    if ok:
        assert load_config(tmp_path / "github").service.web.start_path == path
    else:
        with pytest.raises(ConfigError, match="start_path"):
            load_config(tmp_path / "github")


def test_android_reports_a_link_the_app_could_not_open():
    fake = FakeAdb(replies={"getprop sys.boot_completed": "1", "am start -W": "Error: Activity not started\n"})
    with pytest.raises(EnvError, match="could not open"):
        driver_with(fake, reset="none", start_url="https://github.com/o/r").open()
    with pytest.raises(EnvError, match="refusing to open"):
        driver_with(FakeAdb(), reset="none").open_link("https://github.com/o/r; rm -rf /")


# ----- sites: web.sh <site> and app.sh <site> -----

from parity.cli import build_parser, cmd_app, cmd_web  # noqa: E402
from parity.orchestrator import describe_plan  # noqa: E402
from parity.sites import find_site, host_of, list_sites  # noqa: E402

CONFIG_ROOT = Path(__file__).resolve().parents[1] / "tests" / "data"
REAL_CONFIG_ROOT = Path(__file__).resolve().parents[1] / "config"


def test_a_site_is_found_by_name_or_by_address():
    assert find_site(CONFIG_ROOT, "github").folder == GITHUB
    assert find_site(CONFIG_ROOT, "GitHub").name == "github"
    assert find_site(CONFIG_ROOT, "https://www.github.com/").name == "github"
    assert find_site(CONFIG_ROOT, "github.com").name == "github"
    assert find_site(REAL_CONFIG_ROOT, "gitea").package == "org.mian.gitnex"
    with pytest.raises(ConfigError, match="no site matches 'gitlab.com'") as error:
        find_site(CONFIG_ROOT, "gitlab.com")
    assert "https://github.com" in str(error.value) and "copy config/gitea" in str(error.value)


def test_host_of_ignores_scheme_www_path_and_port():
    assert host_of("https://www.github.com/x") == "github.com"
    assert host_of("github.com") == "github.com"
    assert host_of("http://127.0.0.1:3000") == "127.0.0.1"


def test_a_broken_site_folder_is_reported_not_hidden(tmp_path):
    shutil.copytree(GITHUB, tmp_path / "github")
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "service.toml").write_text("name = 1\n", encoding="utf-8")
    sites, problems = list_sites(tmp_path)
    assert [site.name for site in sites] == ["github"]
    assert len(problems) == 1 and problems[0].startswith("broken:")


def test_the_plan_says_what_is_tested_and_what_passing_means(github_app):
    journeys = github_app.config.journeys
    app_plan = "\n".join(describe_plan(github_app, "android", journeys, "scripted"))
    assert app_plan.startswith("WHAT THIS RUN TESTS")
    assert "com.github.android" in app_plan and "PARITY_OK" in app_plan
    assert "named 'parity-notes-<tag>'" in app_plan
    assert "no LLM: fixed steps" in app_plan
    web_plan = "\n".join(describe_plan(github_app, "web", journeys, "scripted"))
    assert "REFERENCE LEARNED" in web_plan and "Chromium window" in web_plan


def test_web_and_app_commands_are_registered():
    args = build_parser().parse_args(["web", "github", "--journey", "create-issue"])
    assert (args.func, args.site, args.journey, args.sign_in, args.headless) == (
        cmd_web, "github", ["create-issue"], None, False)
    args = build_parser().parse_args(["app", "https://github.com", "--memory", "none", "--sign-in", "manual"])
    assert (args.func, args.site, args.memory, args.sign_in, args.wait_install) == (
        cmd_app, "https://github.com", "none", "manual", 900)


def test_the_run_log_shows_every_line_of_the_memory_the_agent_gets():
    hints = ["REFERENCE FROM THE WEBSITE (the same journey, completed on the website of this service)",
             "Steps on the website (this app's screens and labels may differ; find the equivalent here):",
             "1. Open Manage master data to create a new product."]
    lines = memory_log_lines("[android] new-product-buy", "full", hints)
    assert lines[0] == ("[android] new-product-buy  memory given to the agent: level 'full', 3 lines, in the prompt "
                        "of every step (between the goal and the steps so far):")
    assert lines[1:4] == [f"[android] new-product-buy    | {hint}" for hint in hints]
    assert lines[-1] == "[android] new-product-buy    (end of the memory)"
    none = memory_log_lines("[android] new-product-buy", "none", [])
    assert none == ["[android] new-product-buy  memory given to the agent: level 'none', nothing (the agent gets only the goal)"]


def test_the_plan_of_a_hosted_server_does_not_talk_about_repositories(github_app):
    plan = "\n".join(describe_plan(github_app, "android", github_app.config.journeys, "scripted"))
    site_line = next(line for line in plan.splitlines() if line.startswith("  site "))
    assert "repository" not in site_line
    assert "random tag" in site_line and "[[prepare]] and [[cleanup]]" in site_line


def test_app_and_web_keep_the_sign_in_choice_for_every_sign_in(github_app):
    import inspect

    from parity import cli

    args = build_parser().parse_args(["app", "github", "--sign-in", "scripted"])
    assert cli._use_sign_in_policy(github_app, args) == "scripted"
    assert github_app.sign_in_policy == "scripted"  # read by run_journey's sign-in before each journey
    # Both commands go through it (on 2026-12-03 app.sh computed the choice but did not keep it).
    assert "_use_sign_in_policy(app, args)" in inspect.getsource(cli.cmd_app)
    assert "_use_sign_in_policy(app, args)" in inspect.getsource(cli.cmd_web)
