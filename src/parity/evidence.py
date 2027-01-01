"""Evidence for one journey on one platform, written while the journey runs.

    <journey>/
      goal.txt                   the goal as the agent received it
      steps.jsonl                one line per step: intent, action, target, changed, error, timings, and
                                 the used element's place on the screenshot (bounds: left, top, right, bottom)
      steps/step-01.png          the screen when the step was decided (web: the chosen element outlined)
      steps/step-01-screen.txt   the screen exactly as the agent read it
      steps/step-01-llm.json     the prompt and the model's replies for that step (LLM runs only)
      llm-system-prompt.txt      the fixed instructions sent with every LLM request
      app-log.txt                browser console (web) or the device log, logcat (android)
      state_before.json          what the server stored before the journey
      state_after.json           ... and after it
      record.json                the whole run record (the same format as a memory file)
      reference.json             test runs: the memory this run was compared against
      verdict.json               test runs: the verdict, its reason and the differences

Writing evidence never stops a journey: a failure here is noted in `evidence-errors.txt`.
The account password and the API token are blanked out of everything written.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .models import Observation, StepRecord


class Evidence:
    def __init__(self, folder: Path, redact: Callable[[str], str], *, screenshots: bool = True) -> None:
        self.folder = folder
        self._redact = redact
        self._screenshots = screenshots
        self._steps_dir = folder / "steps"
        self._system_written = False
        self._bounds: dict[int, list[int]] = {}  # step index -> the used element's place, for the step report
        # The run's LLM use so far when a step was decided (calls, input and output tokens): the tokens to the step
        # where a bug showed are read from steps.jsonl (make_bug_folder.py).
        self._usage: dict[str, int] = {}
        folder.mkdir(parents=True, exist_ok=True)

    # ----- plain files -----

    def write_text(self, name: str, text: str) -> None:
        try:
            (self.folder / name).write_bytes(self._redact(text).encode("utf-8"))
        except OSError as exc:
            self._note(f"{name}: {exc}")

    def write_json(self, name: str, data: Any) -> None:
        self.write_text(name, json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n")

    # ----- per step -----

    def picture(self, index: int) -> Path:
        """Where the screen before this step was saved."""
        return self._steps_dir / f"step-{index:02d}.png"

    def before_action(self, step: StepRecord, observation: Observation, policy: Any, driver: Any) -> None:
        """The screen, the LLM exchange and a screenshot, at the moment the step was decided."""
        stem = f"step-{step.index:02d}"
        element_id = step.action.get("element") if isinstance(step.action, dict) else None
        used = next((el for el in observation.elements if el.id == element_id), None)
        if used is not None and used.bounds is not None:
            self._bounds[step.index] = [int(value) for value in used.bounds]
        usage = getattr(policy, "usage", None)
        if callable(usage):
            try:
                self._usage = {key: int(value) for key, value in usage().items()}
            except Exception:  # noqa: BLE001 - a count must never stop a journey
                pass
        try:
            self._steps_dir.mkdir(exist_ok=True)
            (self._steps_dir / f"{stem}-screen.txt").write_bytes(self._redact(observation.render()).encode("utf-8"))
        except OSError as exc:
            self._note(f"{stem} screen: {exc}")
        if step.source not in ("website_memory", "llm_ahead"):  # these steps had no exchange of their own
            self._llm(stem, policy)
        if self._screenshots:
            shoot = getattr(driver, "screenshot", None)
            if shoot is not None:
                try:
                    shoot(self._steps_dir / f"{stem}.png")
                except Exception as exc:  # noqa: BLE001 - a screenshot must never stop a journey
                    self._note(f"{stem} screenshot: {exc}")

    def after_action(self, step: StepRecord, decide_s: float, act_s: float) -> None:
        entry = {
            "step": step.index,
            "source": step.source,
            "observed_at": datetime.now(UTC).isoformat(),
            "intent": step.intent,
            "action": step.action,
            "target": step.target,
            "location": step.location,
            "changed": step.changed,
            "error": step.error,
            "decide_seconds": round(decide_s, 2),
            "act_seconds": round(act_s, 2),
            "bounds": self._bounds.get(step.index),
            "llm_so_far": dict(self._usage) or None,
            **({"hint": step.hint} if step.hint else {}),  # the website hint it worked on
        }
        try:
            with (self.folder / "steps.jsonl").open("ab") as handle:
                handle.write(self._redact(json.dumps(entry, ensure_ascii=False)).encode("utf-8") + b"\n")
        except OSError as exc:
            self._note(f"step {step.index}: {exc}")

    def append(self, name: str, line: str) -> None:
        """One more line of a file that grows during the run."""
        try:
            with (self.folder / name).open("ab") as handle:
                handle.write(self._redact(line).encode("utf-8") + b"\n")
        except OSError as exc:
            self._note(f"{name}: {exc}")

    def _shoot(self, index: int, driver: Any) -> None:
        if self._screenshots:
            try:
                self._steps_dir.mkdir(exist_ok=True)
                driver.screenshot(self.picture(index))
            except Exception as exc:  # noqa: BLE001 - a screenshot must never stop a journey
                self._note(f"step {index} screenshot: {exc}")

    def tool_start(self, driver: Any) -> None:
        """Another tool begins (other_tools.py): the screen it finds."""
        self._shoot(1, driver)

    def tool_step(self, step: StepRecord, decide_s: float, act_s: float, usage: dict[str, int], driver: Any) -> None:
        """An action of another tool, known once it is done; the picture after it is the one before the next."""
        self._usage = dict(usage)
        self.after_action(step, decide_s, act_s)
        self._shoot(step.index + 1, driver)

    def decision_failed(self, index: int, policy: Any, message: str) -> None:
        """The policy could not produce a valid step: keep what the model said."""
        self._llm(f"step-{index:02d}", policy, failure=message)

    # ----- helpers -----

    def _llm(self, stem: str, policy: Any, failure: str | None = None) -> None:
        exchange = getattr(policy, "last_exchange", None)
        if not exchange:
            return
        if not self._system_written:
            system = getattr(policy, "system_prompt", None)
            if system:
                self.write_text("llm-system-prompt.txt", system)
            self._system_written = True
        payload: dict[str, Any] = {"attempts": exchange}
        if failure:
            payload["failure"] = failure
        try:
            self._steps_dir.mkdir(exist_ok=True)
            (self._steps_dir / f"{stem}-llm.json").write_bytes(
                self._redact(json.dumps(payload, indent=2, ensure_ascii=False)).encode("utf-8") + b"\n"
            )
        except OSError as exc:
            self._note(f"{stem} llm: {exc}")

    def _note(self, message: str) -> None:
        try:
            with (self.folder / "evidence-errors.txt").open("a", encoding="utf-8") as handle:
                handle.write(message + "\n")
        except OSError:
            pass
