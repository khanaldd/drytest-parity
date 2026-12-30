"""The standard report of one journey: the website run and the app runs side by side, in plain words.

    <out>/
      README.md            the task; one table with the result of every run; what happened; the bottleneck
      summary.json         the same numbers for scripts
      <run>/steps.md       the log of that run: every step with its annotated screenshot, the screen, what the
                           agent did (its own words and the action), and what happened
      <run>/step-01.jpg    the screenshot of step 1 with a banner (step, screen, action, result) and, when the
                           run recorded it, a box around the element the agent used

A run is one journey evidence folder: results/<site>/runs/runN/<phase>/<journey>/. Every number comes from the
run's own files (record.json, steps.jsonl, verdict.json, memory-level.txt or memory-given.txt, and
steps/step-NN-screen.txt and step-NN.png). Nothing is guessed: a value a run did not record is shown as "-".

The bottleneck of a run is the one thing that cost it the most, found by fixed rules (bottleneck()):
the app crashed; the app did not react to the same control several times; the agent spent its steps on
steps off the path of an app run of the same journey that finished; it ran out of steps; it gave up.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

STATUS_WORDS = {
    "completed": "finished",
    "gave_up": "gave up",
    "step_limit": "ran out of steps",
    "stalled": "stuck (several steps without effect)",
    "stuck": "stopped in a loop (it kept trying the same things after a warning)",
    "crashed": "the app crashed",
    "env_error": "environment problem",
    "expect_failed": "finished, but failed the website's own checks",
    "policy_error": "the LLM gave no usable step",
    "unstable": "website runs disagreed",
}
VERDICT_WORDS = {
    "PARITY_OK": "same data as the website",
    "STATE_MISMATCH": "different data from the website (candidate bug)",
    "TARGET_INCOMPLETE": "not finished (candidate bug)",
    "TARGET_CRASHED": "the app crashed (candidate bug)",
    "REFERENCE_INVALID": "no usable website run",
    "ENV_MISMATCH": "the runs did not start from the same data",
    "TARGET_ERROR": "environment problem",
}
# A step that only leaves a screen or closes something (it brings the agent back, not forward).
_BACK_WORDS = ("close", "navigate back", "btn back", "touch outside", "dismiss", "cancel", "go back")
_REPEATED_NO_EFFECT = 2  # the same control without any effect this many times: the app did not react
_DETOUR_SHARE = 0.3  # this share of a run's steps off the finished run's path: it lost its way


@dataclass
class Step:
    index: int
    intent: str  # the agent's own words
    kind: str  # click, type, select, back, scroll, wait, press, done, fail
    target: str  # the element's name, "" without one
    action: str  # the action in plain words
    screen: str  # the screen it was decided on
    changed: bool | None
    error: str | None
    reason: str  # done / fail: what the agent said
    llm_s: float | None
    act_s: float | None
    bounds: list[int] | None
    picture: Path | None  # the screenshot in the evidence folder
    marks: list[str] = field(default_factory=list)  # no-effect, back, revisit, detour

    @property
    def result(self) -> str:
        if self.kind == "done":
            return "says it is done"
        if self.kind == "fail":
            return "gives up"
        if self.error:
            return "failed: " + self.error.strip().splitlines()[0][:120]
        if self.changed is True:
            return "screen changed"
        if self.changed is False:
            return "no visible effect"
        return "-"


@dataclass
class RunView:
    folder: Path
    name: str  # a folder-safe name: website, app-none-run5, ...
    label: str  # for people: "Website", "App 15.1.0, memory none (run5)"
    platform: str
    app: str
    memory: str  # none, local, raw, plan, full, oracle; "-" for the website run
    status: str
    message: str
    steps: list[Step]
    verdict: str  # PARITY_OK, ...; "reference" for the website run; "-" when there is none
    differences: list[str]
    tokens: int

    @property
    def finished(self) -> bool:
        return self.status == "completed"

    @property
    def llm_seconds(self) -> float:
        return sum(step.llm_s or 0.0 for step in self.steps)

    @property
    def act_seconds(self) -> float:
        return sum(step.act_s or 0.0 for step in self.steps)

    def screens(self) -> list[str]:
        return [step.screen for step in self.steps]


# ----- reading a run -----


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def screen_label(screen_text: str, platform: str, location: str) -> str:
    """A short name for the screen a step was decided on: the page path (web) or the app's screen class and its
    first visible heading (android), from steps/step-NN-screen.txt."""
    fields = {}
    for line in screen_text.splitlines():
        if ": " in line and not line.startswith("["):
            key, value = line.split(": ", 1)
            fields.setdefault(key.strip(), value.strip())
    where = fields.get("location", location) or "?"
    if platform == "web":
        return where.split("?", 1)[0].split("#", 1)[0] or "/"
    activity = where.rsplit("/", 1)[-1].rsplit(".", 1)[-1]
    activity = activity[: -len("Activity")] if activity.endswith("Activity") and len(activity) > 8 else activity
    # The first visible text that names something (unnamed pictures are listed as "Image").
    heading = next((text.strip() for text in fields.get("visible text", "").split(" | ")
                    if len(text.strip()) > 1 and text.strip() != "Image"), "")
    return f"{activity}: {heading[:40]}" if heading else activity


def describe(kind: str, action: dict[str, Any], target: str, platform: str) -> str:
    """The action in plain words: tap "Merge", type "v2.0" into "Title", press Back."""
    name = target if len(target) <= 60 else target[:57] + "..."
    if kind == "click":
        return f'{"tap" if platform == "android" else "click"} "{name}"'
    if kind == "type":
        enter = " and press Enter" if action.get("submit") else ""
        return f'type "{action.get("text", "")}" into "{name}"{enter}'
    if kind == "select":
        return f'choose "{action.get("text", "")}" in "{name}"'
    if kind == "back":
        return "press Back"
    if kind == "long_press":
        return f'hold "{name}"'
    if kind == "scroll":
        return f"scroll {action.get('direction', '')}".strip()
    if kind == "press":
        return f"press the key {action.get('key', '')}".strip()
    if kind == "done":
        return "say it is done"
    if kind == "fail":
        return "give up"
    return kind or "-"


def load_run(folder: Path, name: str | None = None, label: str | None = None) -> RunView:
    """One journey evidence folder as a RunView."""
    record = _json(folder / "record.json")
    if not isinstance(record, dict):
        raise ValueError(f"{folder} has no record.json")
    platform = str(record.get("platform", ""))
    timings: dict[int, dict[str, Any]] = {}
    steps_file = folder / "steps.jsonl"
    if steps_file.is_file():
        for line in steps_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                entry = json.loads(line)
                timings[int(entry.get("step", 0))] = entry
    steps: list[Step] = []
    for raw in record.get("steps", []):
        index = int(raw.get("index", len(steps) + 1))
        action = raw.get("action") or {}
        kind = str(action.get("type", ""))
        target = str((raw.get("target") or {}).get("name") or "")
        stem = folder / "steps" / f"step-{index:02d}"
        screen_file = stem.with_name(stem.name + "-screen.txt")
        screen_text = screen_file.read_text(encoding="utf-8") if screen_file.is_file() else ""
        timing = timings.get(index, {})
        picture = stem.with_name(stem.name + ".png")
        steps.append(Step(
            index=index, intent=str(raw.get("intent", "")), kind=kind, target=target,
            action=describe(kind, action, target, platform),
            screen=screen_label(screen_text, platform, str(raw.get("location", ""))),
            changed=raw.get("changed"), error=raw.get("error"), reason=str(action.get("reason", "") or ""),
            llm_s=timing.get("decide_seconds"), act_s=timing.get("act_seconds"), bounds=timing.get("bounds"),
            picture=picture if picture.is_file() else None,
        ))
    memory = "-"
    if platform != "web":
        level_file, given_file = folder / "memory-level.txt", folder / "memory-given.txt"
        if level_file.is_file():
            memory = level_file.read_text(encoding="utf-8").strip()
        elif given_file.is_file():  # runs before memory-level.txt was written: none, or some memory
            memory = "none" if given_file.read_text(encoding="utf-8").startswith("(nothing") else "full"
    verdict_data = _json(folder / "verdict.json")
    verdict = "reference" if platform == "web" else (verdict_data or {}).get("kind", "-")
    differences = []
    for item in (verdict_data or {}).get("differences", []) or []:
        if isinstance(item, dict):
            path = f"{item.get('label', '')}: {item.get('path', '')}".rstrip(": ")
            differences.append(f"{path}: website={json.dumps(item.get('reference'))} "
                               f"app={json.dumps(item.get('target'))}")
        else:
            differences.append(str(item))
    differences.sort(key=len)  # the short ones (merged: website=true app=false) read best and come first
    usage = record.get("usage") or {}
    app_version = str((record.get("versions") or {}).get("app", "")).split(" ", 1)[-1] if platform != "web" else ""
    run_name = folder.parents[1].name if len(folder.parents) > 1 else folder.name
    default_name = "website" if platform == "web" else f"app-{memory}-{run_name}"
    default_label = "Website" if platform == "web" else f"App {app_version}, memory {memory} ({run_name})"
    view = RunView(
        folder=folder, name=name or default_name, label=label or default_label, platform=platform,
        app=app_version, memory=memory, status=str(record.get("status", "")), message=str(record.get("message", "")),
        steps=steps, verdict=verdict, differences=differences,
        tokens=int(usage.get("input_tokens", 0) or 0) + int(usage.get("output_tokens", 0) or 0),
    )
    _mark(view, None)
    return view


# ----- what happened -----


def _control(step: Step) -> tuple[str, str]:
    """The control a step used, as (action, element name); digits are dropped, so "1 minute ago" in a list row's
    name does not make the same row a different control."""
    return step.kind, "".join(ch for ch in step.target.lower() if not ch.isdigit()).strip()


_ENDINGS = ("done", "fail", "wait")


def align(run: RunView, finished: RunView) -> list[tuple[int, int]]:
    """The steps of `run` that match steps of `finished` in the same order, as (run index, finished index)
    pairs, 0-based: the longest common subsequence of their controls. These steps are on the finished run's
    path; every other step of `run` is off it. Controls, not screens: one Android screen class often holds
    several tabs and sheets (GitNex's RepoDetail holds Issues, Releases and Milestones)."""
    mine = [_control(step) if step.kind not in _ENDINGS else None for step in run.steps]
    theirs = [_control(step) if step.kind not in _ENDINGS else None for step in finished.steps]
    rows, cols = len(mine), len(theirs)
    best = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows - 1, -1, -1):
        for j in range(cols - 1, -1, -1):
            if mine[i] is not None and mine[i] == theirs[j]:
                best[i][j] = best[i + 1][j + 1] + 1
            else:
                best[i][j] = max(best[i + 1][j], best[i][j + 1])
    pairs: list[tuple[int, int]] = []
    i = j = 0
    while i < rows and j < cols:
        if mine[i] is not None and mine[i] == theirs[j]:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif best[i + 1][j] >= best[i][j + 1]:
            i += 1
        else:
            j += 1
    return pairs


def _mark(run: RunView, finished: RunView | None) -> None:
    """Marks on each step: no-effect, back, revisit, and (with a finished run to compare) detour: a step that is
    not on the finished run's path (align())."""
    seen: set[str] = set()
    on_path = {i for i, _ in align(run, finished)} if finished is not None else None
    previous = ""
    for position, step in enumerate(run.steps):
        marks = []
        if step.changed is False and not step.error and step.kind not in _ENDINGS:
            marks.append("no-effect")
        if step.kind == "back" or any(word in step.target.lower() for word in _BACK_WORDS):
            marks.append("back")
        if step.screen in seen and step.screen != previous:
            marks.append("revisit")
        if on_path is not None and step.kind not in _ENDINGS and position not in on_path:
            marks.append("detour")
        seen.add(step.screen)
        previous = step.screen
        step.marks = marks


def path_of(run: RunView) -> str:
    """The screens of a run in order, with repeats in a row counted: A -> B (x3) -> C."""
    parts: list[str] = []
    counts: list[int] = []
    for screen in run.screens():
        if parts and parts[-1] == screen:
            counts[-1] += 1
        else:
            parts.append(screen)
            counts.append(1)
    return " -> ".join(f"{p} (x{c})" if c > 1 else p for p, c in zip(parts, counts, strict=True)) or "-"


def _lost_way_facts(run: RunView, finished: RunView, detour: list[Step]) -> list[str]:
    """Where the run got stuck (the biggest gap between two of its steps that follow each other on the finished
    run's path), what it did there, and how far along the path it got."""
    pairs = align(run, finished)
    facts: list[str] = []
    if pairs:
        # The two path steps with the most off-path steps between them in this run (from the start: before the
        # first path step).
        gaps = [((pairs[0][0]) - pairs[0][1], -1, -1, pairs[0][0], pairs[0][1])]
        gaps += [((i2 - i1) - (j2 - j1), i1, j1, i2, j2) for (i1, j1), (i2, j2) in zip(pairs, pairs[1:], strict=False)]
        extra, i1, j1, i2, j2 = max(gaps)
        if extra > 0:
            before = run.steps[i1].action if i1 >= 0 else "the start"
            took = j2 - j1
            facts.append(f"Stuck before the step {finished.steps[j2].action}. The finished run took it "
                         f"{took} step{'s' if took != 1 else ''} after {before} (its step {j2 + 1}); this run needed "
                         f"{i2 - i1} steps to get there (steps {i1 + 2} to {i2 + 1}).")
        left = [step for step in finished.steps[pairs[-1][1] + 1:] if step.kind not in _ENDINGS]
        if left:
            facts.append(f"It stopped {len(left)} step{'s' if len(left) != 1 else ''} short of the finished run's "
                         f"end; the next one there: {left[0].action}.")
    used = Counter(step.action for step in detour).most_common(4)
    facts.append("Off the path, it mostly did: "
                 + "; ".join(action + (f" ({count} times)" if count > 1 else "") for action, count in used) + ".")
    return facts


def bottleneck(run: RunView, finished: RunView | None, reference_steps: int | None) -> tuple[str, list[str]]:
    """The one thing that cost this run the most, in one sentence, and the facts behind it."""
    if run.status == "policy_error":
        # The message carries the head of the raw reply (policy.LLMPolicy), so summary.json shows
        # whether the model answered empty, in prose, or with gateway error text. A website run that
        # died this way is no reference either, so this comes before the web line below.
        return (f"The LLM gave no usable step: {run.message}" if run.message
                else "The LLM gave no usable step.", [])
    if run.platform == "web":
        return ("none: this is the reference", [])
    steps = len(run.steps)
    if run.status == "crashed":
        return ("The app crashed.", [run.message] if run.message else [])
    if run.status == "env_error":
        return ("An environment problem (not the app, not the agent): " + run.message[:200], [])
    no_effect = Counter(step.target or step.action for step in run.steps if "no-effect" in step.marks)
    control, times = (no_effect.most_common(1)[0] if no_effect else ("", 0))
    if not run.finished and times >= _REPEATED_NO_EFFECT:
        at = ", ".join(str(step.index) for step in run.steps
                       if "no-effect" in step.marks and (step.target or step.action) == control)
        details = [f'"{control}" was used {times} times (steps {at}) and the screen never changed.']
        details += [f"Server: {difference}" for difference in run.differences[:4]]
        return (f'The app did not react: the agent used "{control[:60]}" {times} times without any change.', details)
    detour = [step for step in run.steps if "detour" in step.marks]
    if not run.finished and finished is not None and steps and len(detour) / steps >= _DETOUR_SHARE:
        return (f"The agent lost its way: {len(detour)} of {steps} steps were off the path of the run that "
                f"finished ({finished.label}).", _lost_way_facts(run, finished, detour))
    if run.status == "step_limit":
        where = Counter(run.screens()).most_common(3)
        return (f"The agent ran out of steps ({steps}).", [f"{count} steps on {screen}" for screen, count in where])
    if not run.finished:
        last = run.steps[-1] if run.steps else None
        said = last.reason if last is not None and last.reason else run.message
        return (f"The agent stopped ({STATUS_WORDS.get(run.status, run.status)}): {said[:220]}", [])
    details = []
    slow = max(run.steps, key=lambda step: step.llm_s or 0.0, default=None)
    if slow is not None and (slow.llm_s or 0) >= 60:
        details.append(f"The slowest step was step {slow.index}: the LLM took {slow.llm_s:.0f} s to decide it.")
    extra = f" (website: {reference_steps})" if reference_steps else ""
    if run.verdict == "STATE_MISMATCH":
        return ("No navigation problem, but the app stored different data from the website.",
                [f"Server: {difference}" for difference in run.differences[:6]] + details)
    return (f"None: finished in {steps} steps{extra}.", details)


# ----- writing it -----


def _font(size: int) -> Any:
    from PIL import ImageFont

    return ImageFont.load_default(size=size)


def banner_colour(step: Step) -> tuple[int, int, int]:
    """Blue: the agent ends the run; red: failed, gave up, or off the path of the run that finished; amber: no
    effect; green: the screen changed."""
    if step.kind == "done":
        return (43, 85, 199)
    if step.kind == "fail" or step.error or "detour" in step.marks:
        return (176, 40, 31)
    if "no-effect" in step.marks:
        return (176, 104, 0)
    return (23, 112, 63)


def _wrap(draw: Any, text: str, font: Any, width: int) -> list[str]:
    """`text` in lines no wider than `width` pixels."""
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and draw.textlength(trial, font=font) > width:
            lines.append(current)
            current = word
        else:
            current = trial
    return [*lines, current] if current else lines


def annotate(step: Step, total: int, platform: str, target: Path) -> bool:
    """The step's screenshot with a banner on top and a box around the element used. False without a picture."""
    if step.picture is None:
        return False
    from PIL import Image, ImageDraw

    shot = Image.open(step.picture).convert("RGB")
    colour = banner_colour(step)
    if step.bounds and len(step.bounds) == 4:
        line = max(6, shot.width // 120)
        ImageDraw.Draw(shot).rectangle(step.bounds, outline=(230, 0, 120), width=line)
    width = 540 if platform == "android" else 960
    shot = shot.resize((width, round(shot.height * width / shot.width)))
    pad, gap = 12, 5
    big, normal = _font(26), _font(19)
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    note = "; ".join(MARK_WORDS[mark] for mark in step.marks if mark in MARK_WORDS)
    lines: list[tuple[str, Any]] = [(f"Step {step.index} of {total}", big)]
    for label, text in (("Screen", step.screen), ("Did", step.action), ("Result", step.result),
                        ("Note", note), ("Agent", f'"{step.intent}"')):
        if text:
            lines += [(part, normal) for part in _wrap(measure, f"{label}: {text}", normal, width - 2 * pad)[:3]]
    height = pad * 2 + sum((26 if font is big else 19) + gap for _, font in lines)
    banner = Image.new("RGB", (width, height), colour)
    draw = ImageDraw.Draw(banner)
    y = pad
    for text, font in lines:
        draw.text((pad, y), text, fill=(255, 255, 255), font=font)
        y += (26 if font is big else 19) + gap
    page = Image.new("RGB", (width, banner.height + shot.height), (255, 255, 255))
    page.paste(banner, (0, 0))
    page.paste(shot, (0, banner.height))
    target.parent.mkdir(parents=True, exist_ok=True)
    page.save(target, quality=82)
    return True


def _md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


MARK_WORDS = {"no-effect": "no effect", "back": "going back", "revisit": "back to a screen seen before",
              "detour": "off the path of the run that finished"}


def write_run_log(run: RunView, out: Path, headline: str) -> None:
    folder = out / run.name
    folder.mkdir(parents=True, exist_ok=True)
    total = len(run.steps)
    rows = []
    for step in run.steps:
        picture = f"step-{step.index:02d}.jpg"
        has = annotate(step, total, run.platform, folder / picture)
        cell = f'[<img src="{picture}" width="150">]({picture})' if has else "-"
        timing = f"{step.llm_s:.0f}" if step.llm_s is not None else "-"
        marks = ", ".join(MARK_WORDS[mark] for mark in step.marks) or ""
        rows.append(f"| {step.index} | {cell} | {_md(step.screen)} | {_md(step.intent)} | {_md(step.action)} | "
                    f"{_md(step.result)} | {timing} | {marks} |")
    videos = sorted(run.folder.glob("recording*.mp4")) + sorted(run.folder.glob("recording*.webm"))
    links = ", ".join(f"[{video.name}]({os.path.relpath(video, folder).replace(os.sep, '/')})" for video in videos)
    text = [
        f"# {run.label}: every step",
        "",
        f"- **How it ended:** {STATUS_WORDS.get(run.status, run.status)}"
        + (f" ({run.message})" if run.message else ""),
        f"- **Verdict:** {run.verdict}" + (f" ({VERDICT_WORDS[run.verdict]})" if run.verdict in VERDICT_WORDS else ""),
        f"- **Bottleneck:** {headline}",
        f"- **Steps:** {total}; LLM time {run.llm_seconds:.0f} s; action time {run.act_seconds:.0f} s; "
        f"tokens {run.tokens:,}",
        f"- **Screen recording:** {links or 'none (the run was made without --record)'}",
        f"- **Evidence folder:** `{run.folder}`",
        "",
        "Each picture is the screen when the agent decided the step. The banner says the step, the screen, what "
        "the agent did, what happened, and the agent's own words. A pink box marks the element it used, when "
        "the run recorded where it was.",
        "",
        "| Step | Screen picture | Screen | The agent's words | What it did | What happened | LLM s | Note |",
        "|---|---|---|---|---|---|---|---|",
        *rows,
        "",
    ]
    (folder / "steps.md").write_bytes("\n".join(text).encode("utf-8"))


def write_report(runs: list[RunView], out: Path, title: str, goal: str) -> dict[str, Any]:
    """README.md, summary.json and one steps.md with annotated pictures per run. Returns the summary."""
    out.mkdir(parents=True, exist_ok=True)
    reference = next((run for run in runs if run.platform == "web"), None)
    apps = [run for run in runs if run.platform != "web"]
    finished = next((run for run in reversed(apps) if run.finished), None)  # the newest finished app run
    summary: dict[str, Any] = {"journey": title, "goal": goal, "runs": []}
    headlines: dict[str, tuple[str, list[str]]] = {}
    for run in runs:
        # Detours are counted only for a run that did not finish: they explain why it did not.
        compare_with = finished if (finished is not None and not run.finished and run.platform != "web") else None
        _mark(run, compare_with)
        headlines[run.name] = bottleneck(run, compare_with, len(reference.steps) if reference else None)
        write_run_log(run, out, headlines[run.name][0])
        summary["runs"].append({
            "name": run.name, "label": run.label, "platform": run.platform, "app": run.app, "memory": run.memory,
            "status": run.status, "finished": run.finished, "steps": len(run.steps), "verdict": run.verdict,
            "tokens": run.tokens, "llm_seconds": round(run.llm_seconds, 1),
            "no_effect_steps": sum("no-effect" in step.marks for step in run.steps),
            "back_steps": sum("back" in step.marks for step in run.steps),
            "detour_steps": sum("detour" in step.marks for step in run.steps),
            "bottleneck": headlines[run.name][0], "evidence": str(run.folder),
        })

    def cell(run: RunView, what: str) -> str:
        if what == "finished":
            return "yes" if run.finished else f"**no: {STATUS_WORDS.get(run.status, run.status)}**"
        if what == "steps":
            return str(len(run.steps))
        if what == "data":
            if run.platform == "web":
                return "the reference"
            if run.verdict == "PARITY_OK":
                return "same as the website"
            return "**different:** " + "; ".join(run.differences[:2]) if run.differences else "-"
        if what == "verdict":
            words = VERDICT_WORDS.get(run.verdict, "")
            return f"{run.verdict}" + (f" ({words})" if words else "")
        if what == "memory":
            return "-" if run.platform == "web" else run.memory
        if what == "time":
            return f"{run.llm_seconds:.0f} s"
        if what == "tokens":
            return f"{run.tokens:,}"
        if what == "lost":
            if run.platform == "web":
                return "-"
            return (f"{sum('no-effect' in s.marks for s in run.steps)} no effect, "
                    f"{sum('back' in s.marks for s in run.steps)} going back, "
                    f"{sum('detour' in s.marks for s in run.steps)} off the path of the run that finished")
        if what == "bottleneck":
            return headlines[run.name][0]
        return "-"

    # The main table: the website and the newest app run of each setting (app version, memory level).
    newest: dict[tuple[str, str], RunView] = {}
    for run in apps:
        newest[(run.app, run.memory)] = run
    main = ([reference] if reference else []) + list(newest.values())
    rows = [("Memory given to the app agent", "memory"), ("Finished?", "finished"), ("Steps", "steps"),
            ("Steps that did not help", "lost"), ("Server data", "data"), ("Verdict", "verdict"),
            ("LLM time", "time"), ("LLM tokens", "tokens"), ("Bottleneck", "bottleneck")]
    header = "| | " + " | ".join(_md(run.label) for run in main) + " |"
    lines = [
        f"# {title}",
        "",
        f"**Task (the same for every run):** {goal}",
        "",
        "## 1. Result",
        "",
        header,
        "|---|" + "---|" * len(main),
        *(f"| {name} | " + " | ".join(_md(cell(run, what)) for run in main) + " |" for name, what in rows),
        "",
        "## 2. What happened",
        "",
    ]
    for run in main:
        headline, details = headlines[run.name]
        lines += [
            f"### {run.label}: {STATUS_WORDS.get(run.status, run.status)}, {len(run.steps)} steps",
            "",
            # Page addresses read well; Android screen classes do not (one class holds many tabs and sheets).
            *([f"- **Pages, in order:** {path_of(run)}"] if run.platform == "web" else []),
            f"- **Bottleneck:** {headline}",
            *(f"  - {detail}" for detail in details),
            f"- **Every step, annotated:** [{run.name}/steps.md]({run.name}/steps.md)",
            "",
        ]
    lines += [
        "## 3. All runs of this journey",
        "",
        "| Run | Memory | Finished? | Steps | Verdict | Bottleneck | Every step |",
        "|---|---|---|---|---|---|---|",
        *(f"| {_md(run.label)} | {cell(run, 'memory')} | {_md(cell(run, 'finished'))} | {len(run.steps)} | "
          f"{run.verdict} | {_md(headlines[run.name][0])} | [{run.name}/steps.md]({run.name}/steps.md) |"
          for run in runs),
        "",
        "## 4. How to read this",
        "",
        "- One step = the agent read the screen and did one thing. The website run is the reference: the app "
        "runs are compared with what it stored on the server.",
        "- **Steps that did not help:** *no effect* = the screen did not change; *going back* = Back, Close or "
        "a tap outside; *off the path* = the step is not one of the steps of the app run that finished, taken "
        "in the same order (counted for runs that did not finish, when another app run did).",
        "- **Bottleneck:** the one thing that cost the run the most, found by fixed rules: the app crashed; the "
        "app did not react to the same control twice or more; at least 30% of the steps were off the path of "
        "the run that finished; the run ran out of steps; the agent gave up.",
        "",
    ]
    (out / "README.md").write_bytes("\n".join(lines).encode("utf-8"))
    (out / "summary.json").write_bytes((json.dumps(summary, indent=2) + "\n").encode("utf-8"))
    return summary


# ----- finding the runs of a journey -----


def journey_folders(runs_dir: Path, journey: str) -> list[Path]:
    """Every evidence folder of a journey in a site's run folders (website and app), oldest first."""
    found = [path.parent for path in runs_dir.glob(f"run*/*/{journey}/record.json")]

    def started(folder: Path) -> str:
        record = _json(folder / "record.json") or {}
        return str(record.get("started_at", ""))

    return sorted(found, key=started)


def pick_runs(runs_dir: Path, journey: str, reference_started: str | None, only: list[str] | None) -> list[Path]:
    """The website run the memory came from (matched by its start time; else the newest website run), and the
    app runs after it; with `only`, just the app runs in those run folders (run4, run5)."""
    folders = journey_folders(runs_dir, journey)
    webs = [f for f in folders if (_json(f / "record.json") or {}).get("platform") == "web"]
    reference = next((f for f in webs if reference_started and
                      (_json(f / "record.json") or {}).get("started_at") == reference_started), None)
    if reference is None and webs:
        reference = webs[-1]
    since = (_json(reference / "record.json") or {}).get("started_at", "") if reference else ""
    apps = [f for f in folders if (_json(f / "record.json") or {}).get("platform") != "web"
            and str((_json(f / "record.json") or {}).get("started_at", "")) >= str(since)
            and not f.parent.name.endswith("-replay")]
    if only:
        apps = [f for f in apps if f.parents[1].name in only]
    return ([reference] if reference else []) + apps
