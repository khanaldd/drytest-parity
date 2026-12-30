"""The step report (journey_report.py) on small fake evidence folders: the facts, the bottleneck rules, the files."""

import json
from pathlib import Path

from PIL import Image

from parity.journey_report import (
    annotate,
    banner_colour,
    bottleneck,
    describe,
    load_run,
    pick_runs,
    screen_label,
    write_report,
)

GOAL = "Create milestone 'v2.0', then an issue in it."


def make_run(root: Path, run: str, phase: str, platform: str, started: str, status: str, steps: list[dict],
             memory: str | None = None, verdict: dict | None = None, message: str = "") -> Path:
    """A journey evidence folder as the tool writes it. Each step: intent, kind, target, changed, screen."""
    folder = root / run / phase / "milestone-issue"
    (folder / "steps").mkdir(parents=True)
    records, lines = [], []
    for number, step in enumerate(steps, start=1):
        action = {"type": step["kind"]}
        if step["kind"] == "type":
            action["text"] = step.get("text", "v2.0")
        if step["kind"] in ("done", "fail"):
            action["reason"] = step.get("reason", "")
        target = {"role": "button", "name": step["target"]} if step.get("target") else None
        records.append({"index": number, "intent": step["intent"], "action": action, "target": target,
                        "location": step.get("location", "org.app/.activities.RepoDetailActivity"),
                        "changed": step.get("changed", True), "error": step.get("error")})
        lines.append(json.dumps({"step": number, "decide_seconds": step.get("llm", 3.0), "act_seconds": 1.0,
                                 "bounds": step.get("bounds")}))
        size = (108, 240) if platform == "android" else (128, 90)
        Image.new("RGB", size, (240, 240, 240)).save(folder / "steps" / f"step-{number:02d}.png")
        location = step.get("location", "/demo" if platform == "web" else "org.app/.activities.RepoDetailActivity")
        (folder / "steps" / f"step-{number:02d}-screen.txt").write_text(
            f"location: {location}\ntitle: t\nvisible text: {step.get('screen', '')}\nelements:\n[0] button \"x\"\n",
            encoding="utf-8")
    record = {"journey_id": "milestone-issue", "platform": platform, "goal": GOAL, "status": status,
              "message": message, "steps": records, "started_at": started,
              "versions": {"app": "org.app 15.1.0"} if platform == "android" else {"browser": "chromium"},
              "usage": {"input_tokens": 1000, "output_tokens": 50}}
    (folder / "record.json").write_text(json.dumps(record), encoding="utf-8")
    (folder / "steps.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "goal.txt").write_text(GOAL + "\n", encoding="utf-8")
    if memory is not None:
        (folder / "memory-level.txt").write_text(memory + "\n", encoding="utf-8")
    if verdict is not None:
        (folder / "verdict.json").write_text(json.dumps(verdict), encoding="utf-8")
    return folder


WEB = [{"intent": "Open the repository", "kind": "click", "target": "tester/demo"},
       {"intent": "Open milestones", "kind": "click", "target": "Milestones"},
       {"intent": "Finish", "kind": "done", "reason": "made"}]
FOUND = [{"intent": "Open my repositories", "kind": "click", "target": "My Repositories"},
         {"intent": "Open Releases", "kind": "click", "target": "btn nav releases"},
         {"intent": "Open Milestones", "kind": "click", "target": "btn nav milestones", "bounds": [10, 200, 50, 230]},
         {"intent": "Enter the title", "kind": "type", "target": "Title"},
         {"intent": "Finish", "kind": "done", "reason": "done"}]
LOST = [{"intent": "Open my repositories", "kind": "click", "target": "My Repositories"},
        {"intent": "Look in settings", "kind": "click", "target": "Image Settings", "screen": "Repository Settings",
         "location": "org.app/.activities.RepositorySettingsActivity"},
        {"intent": "Go back", "kind": "back"},
        {"intent": "Look in the filter", "kind": "click", "target": "Search & filter"},
        {"intent": "Close the filter", "kind": "click", "target": "Close", "changed": False},
        {"intent": "Open Releases", "kind": "click", "target": "btn nav releases"},
        {"intent": "Out of steps", "kind": "fail", "reason": "the step limit was reached"}]
OK = {"kind": "PARITY_OK", "differences": []}
NOT_DONE = {"kind": "TARGET_INCOMPLETE",
            "differences": [{"label": "issue_meta", "path": "data.length", "reference": 2, "target": 1}]}


def test_load_run_reads_steps_screens_memory_and_differences(tmp_path):
    folder = make_run(tmp_path, "run2", "test-android", "android", "2026-12-02T05:28:31Z", "step_limit", LOST,
                      memory="none", verdict=NOT_DONE, message="not finished after 7 steps")
    run = load_run(folder)
    assert run.name == "app-none-run2" and run.label == "App 15.1.0, memory none (run2)"
    assert (run.platform, run.app, run.memory, run.verdict, run.tokens) == ("android", "15.1.0", "none",
                                                                            "TARGET_INCOMPLETE", 1050)
    assert run.differences == ["issue_meta: data.length: website=2 app=1"]
    assert [step.screen for step in run.steps][:2] == ["RepoDetail", "RepositorySettings: Repository Settings"]
    assert run.steps[1].action == 'tap "Image Settings"' and run.steps[2].action == "press Back"
    assert run.steps[4].result == "no visible effect" and run.steps[6].result == "gives up"
    assert all(step.picture is not None for step in run.steps)


def test_memory_level_of_runs_older_than_memory_level_txt(tmp_path):
    folder = make_run(tmp_path, "run3", "test-android", "android", "2026-12-02T05:36:00Z", "completed", FOUND)
    (folder / "memory-given.txt").write_text("(nothing: memory level 'none')\n", encoding="utf-8")
    assert load_run(folder).memory == "none"
    (folder / "memory-given.txt").write_text("REFERENCE FROM THE WEBSITE ...\n", encoding="utf-8")
    assert load_run(folder).memory == "full"


def test_screen_labels_and_actions_in_plain_words():
    assert screen_label("location: /tester/demo/issues?state=open\n", "web", "") == "/tester/demo/issues"
    text = "location: org.mian.gitnex/.activities.RepoDetailActivity\nvisible text: Image | tester/demo | x\n"
    assert screen_label(text, "android", "") == "RepoDetail: tester/demo"  # "Image" names nothing
    assert describe("type", {"type": "type", "text": "v2.0", "submit": True}, "Title", "android") == \
        'type "v2.0" into "Title" and press Enter'
    assert describe("click", {"type": "click"}, "Merge", "web") == 'click "Merge"'


def test_bottleneck_lost_way_against_a_finished_run(tmp_path):
    found = load_run(make_run(tmp_path, "run3", "test-android", "android", "2", "completed", FOUND, "full", OK))
    lost = load_run(make_run(tmp_path, "run2", "test-android", "android", "1", "step_limit", LOST, "none",
                             NOT_DONE))
    from parity.journey_report import _mark

    _mark(lost, found)
    headline, details = bottleneck(lost, found, 3)
    # On the finished run's path: My Repositories (1) and Releases (6). Settings, Back, Search & filter and
    # Close (2 to 5) are off it.
    assert headline == ("The agent lost its way: 4 of 7 steps were off the path of the run that finished "
                        "(App 15.1.0, memory full (run3)).")
    assert details[0] == ('Stuck before the step tap "btn nav releases". The finished run took it 1 step after '
                          'tap "My Repositories" (its step 2); this run needed 5 steps to get there (steps 2 to 6).')
    assert details[1] == ("It stopped 2 steps short of the finished run's end; the next one there: "
                          'tap "btn nav milestones".')
    assert details[2].startswith('Off the path, it mostly did: tap "Image Settings"')
    assert [step.index for step in lost.steps if "detour" in step.marks] == [2, 3, 4, 5]
    _mark(found, None)
    assert bottleneck(found, None, 3)[0] == "None: finished in 5 steps (website: 3)."


def test_bottleneck_the_app_does_not_react(tmp_path):
    merge = [{"intent": "Open the form", "kind": "click", "target": "Actions"},
             {"intent": "Merge", "kind": "click", "target": "Merge", "changed": False},
             {"intent": "Merge again", "kind": "click", "target": "Merge", "changed": False},
             {"intent": "Give up", "kind": "fail", "reason": "Merge does nothing"}]
    verdict = {"kind": "TARGET_INCOMPLETE", "differences": [{"label": "pull", "path": "data.merged",
                                                             "reference": True, "target": False}]}
    run = load_run(make_run(tmp_path, "run5", "test-android", "android", "1", "gave_up", merge, "none", verdict))
    headline, details = bottleneck(run, None, 5)
    assert headline == 'The app did not react: the agent used "Merge" 2 times without any change.'
    assert details == ['"Merge" was used 2 times (steps 2, 3) and the screen never changed.',
                       "Server: pull: data.merged: website=true app=false"]


def test_bottleneck_other_endings(tmp_path):
    lost = load_run(make_run(tmp_path, "run2", "test-android", "android", "1", "step_limit", LOST, "none"))
    assert bottleneck(lost, None, 3)[0] == "The agent ran out of steps (7)."
    crashed = load_run(make_run(tmp_path, "run4", "test-android", "android", "1", "crashed", LOST[:2], "none",
                                message="the app under test crashed"))
    assert bottleneck(crashed, None, 3)[0] == "The app crashed."
    web = load_run(make_run(tmp_path, "run1", "learn", "web", "0", "completed", WEB))
    assert bottleneck(web, None, 3)[0] == "none: this is the reference"


def test_annotate_draws_the_banner_and_a_box_around_the_element(tmp_path):
    run = load_run(make_run(tmp_path, "run3", "test-android", "android", "2", "completed", FOUND, "full", OK))
    step = run.steps[2]  # the one with bounds
    assert annotate(step, len(run.steps), "android", tmp_path / "a.jpg")
    picture = Image.open(tmp_path / "a.jpg")
    assert picture.width == 540 and picture.height > 1200  # the banner sits above the 540x1200 screen
    banner_pixel = picture.getpixel((2, 2))
    assert abs(banner_pixel[1] - 112) < 30  # green: the screen changed, a control the finished run also used
    assert banner_colour(run.steps[4]) == (43, 85, 199)  # done: blue
    no_picture = run.steps[0]
    no_picture.picture = None
    assert not annotate(no_picture, 5, "android", tmp_path / "b.jpg")


def test_write_report_files_and_tables(tmp_path):
    web = make_run(tmp_path, "run1", "learn", "web", "2026-12-02T05:25:09Z", "completed", WEB)
    lost = make_run(tmp_path, "run2", "test-android", "android", "2026-12-02T05:28:31Z", "step_limit", LOST,
                    "none", NOT_DONE)
    found = make_run(tmp_path, "run3", "test-android", "android", "2026-12-02T05:36:09Z", "completed", FOUND,
                     "full", OK)
    out = tmp_path / "report"
    summary = write_report([load_run(web), load_run(lost), load_run(found)], out, "site: milestone-issue", GOAL)
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert readme.startswith("# site: milestone-issue\n\n**Task (the same for every run):** Create milestone")
    assert "| | Website | App 15.1.0, memory none (run2) | App 15.1.0, memory full (run3) |" in readme
    assert "| Finished? | yes | **no: ran out of steps** | yes |" in readme
    assert "The agent lost its way: 4 of 7 steps were off the path of the run that finished" in readme
    assert "[app-none-run2/steps.md](app-none-run2/steps.md)" in readme
    assert "## 3. All runs of this journey" in readme
    for name, count in (("website", 3), ("app-none-run2", 7), ("app-full-run3", 5)):
        assert len(list((out / name).glob("step-*.jpg"))) == count
        assert (out / name / "steps.md").is_file()
    steps_md = (out / "app-none-run2" / "steps.md").read_text(encoding="utf-8")
    assert '| 2 | [<img src="step-02.jpg" width="150">](step-02.jpg) | RepositorySettings: Repository Settings |' \
        in steps_md
    assert "off the path of the run that finished" in steps_md
    assert "- **Screen recording:** none (the run was made without --record)" in steps_md
    (found / "recording-01.mp4").write_bytes(b"mp4")
    write_report([load_run(web), load_run(lost), load_run(found)], out, "site: milestone-issue", GOAL)
    found_md = (out / "app-full-run3" / "steps.md").read_text(encoding="utf-8")
    assert "- **Screen recording:** [recording-01.mp4](../../run3/test-android/milestone-issue/recording-01.mp4)"         in found_md
    lost_summary = summary["runs"][1]
    assert (lost_summary["steps"], lost_summary["detour_steps"], lost_summary["no_effect_steps"],
            lost_summary["back_steps"]) == (7, 4, 1, 2)
    assert json.loads((out / "summary.json").read_text(encoding="utf-8"))["runs"][2]["finished"] is True


def test_the_main_table_shows_the_newest_run_of_each_setting(tmp_path):
    web = make_run(tmp_path, "run1", "learn", "web", "1", "completed", WEB)
    old = make_run(tmp_path, "run2", "test-android", "android", "2", "step_limit", LOST, "none")
    new = make_run(tmp_path, "run4", "test-android", "android", "4", "step_limit", LOST, "none")
    write_report([load_run(web), load_run(old), load_run(new)], tmp_path / "r", "t", GOAL)
    readme = (tmp_path / "r" / "README.md").read_text(encoding="utf-8")
    assert "| | Website | App 15.1.0, memory none (run4) |" in readme  # run2 only in the list of all runs
    assert "| App 15.1.0, memory none (run2) | none |" in readme


def test_pick_runs_starts_at_the_memory_website_run(tmp_path):
    early_app = make_run(tmp_path, "run1", "test-android", "android", "2026-12-01T01:00:00Z", "completed", FOUND)
    old_web = make_run(tmp_path, "run2", "learn", "web", "2026-12-01T02:00:00Z", "completed", WEB)
    web = make_run(tmp_path, "run3", "learn", "web", "2026-12-02T05:25:09Z", "completed", WEB)
    app_a = make_run(tmp_path, "run4", "test-android", "android", "2026-12-02T05:28:31Z", "step_limit", LOST)
    app_b = make_run(tmp_path, "run5", "test-android-fixed", "android", "2026-12-02T05:36:09Z", "completed", FOUND)
    assert pick_runs(tmp_path, "milestone-issue", "2026-12-02T05:25:09Z", None) == [web, app_a, app_b]
    assert pick_runs(tmp_path, "milestone-issue", "2026-12-01T02:00:00Z", ["run5"]) == [old_web, app_b]
    assert pick_runs(tmp_path, "milestone-issue", None, None)[0] == web  # no memory: the newest website run
    assert early_app not in pick_runs(tmp_path, "milestone-issue", "2026-12-02T05:25:09Z", None)


def test_report_command_is_in_the_parser():
    from parity.cli import build_parser

    args = build_parser().parse_args(["report", "gitnex-long", "--journey", "milestone-issue", "--runs", "run6,run7"])
    assert (args.site, args.journey, args.runs) == ("gitnex-long", ["milestone-issue"], "run6,run7")


def test_bottleneck_a_policy_error_carries_the_reply_head(tmp_path):
    message = "no valid decision after 6 attempts at step 1: the reply is not valid JSON; reply head: 'prose'"
    web = load_run(make_run(tmp_path, "run1", "learn", "web", "0", "policy_error", [], message=message))
    headline, _details = bottleneck(web, None, None)
    assert headline == f"The LLM gave no usable step: {message}"
    app = load_run(make_run(tmp_path, "run2", "test-android", "android", "1", "policy_error", [], "none",
                            message=message))
    assert bottleneck(app, None, 3)[0] == headline
