"""The tool, not the LLM, decides when an app run is over: when the app has made the change the website made.

The website run is the reference: comparing its stored data before and after shows what the task changes on the
server, for example one more bill, or one more product and one more stock entry, or a field of the seed torrent.
After every step of an app run the tool reads the same data. As soon as the app has made the same kind of change
(the same number of new or removed entries in every list the website changed, and some change in every other part
the website changed), the run ends and its stored data is compared with the website's.

Until 2026-12-07 the LLM decided when it was done, and what it did after the important step changed the result:
in MoneyBuster #75 the agent reopened the new bill, saw that its comment was lost (the bug) and typed it again, so
the stored data matched the website; in Grocy #758 the agent bought 2 Kilogrammes (2000 were stored: the bug) and
then kept examining the unit screens until the loop guard stopped it, so the run counted as unfinished. Ending at
the change keeps what the app stored the first time, which is what a user would get.

When the app never makes the change (the bug can be that nothing is stored), the LLM still ends the run with done or
fail, and the step and loop limits still apply.
"""

from __future__ import annotations

from typing import Any

from .errors import EnvError


def _data(state: dict[str, Any], probe: str) -> Any:
    entry = state.get(probe)
    return entry.get("data") if isinstance(entry, dict) else None


def _listed(old: Any, new: Any) -> Any:
    """A list that could not be read before (its parent did not exist yet: a new repository's milestones) held no
    entries: [] then, so that a list that appears empty is no change and one that appears with entries counts them
    (2026-12-07)."""
    return [] if old is None and isinstance(new, list) else old


def website_change(before: dict[str, Any], after: dict[str, Any]) -> dict[str, int | None]:
    """What the website run changed: probe -> the change in its number of entries (a list probe whose count changed),
    or None (the probe changed in some other way: a field, or an object probe)."""
    change: dict[str, int | None] = {}
    for probe in after:
        old, new = _listed(_data(before, probe), _data(after, probe)), _data(after, probe)
        if old == new:
            continue
        if isinstance(old, list) and isinstance(new, list) and len(new) != len(old):
            change[probe] = len(new) - len(old)
        else:
            change[probe] = None
    return change


def change_made(wanted: dict[str, int | None], before: dict[str, Any], now: dict[str, Any]) -> str | None:
    """Why the app run can end now (it made every change in `wanted`), or None while some change is missing."""
    if not wanted:
        return None  # the website changed nothing that is read: there is nothing to wait for
    parts = []
    for probe, count in wanted.items():
        old, new = _listed(_data(before, probe), _data(now, probe)), _data(now, probe)
        if count is not None:
            if not (isinstance(old, list) and isinstance(new, list)) or len(new) - len(old) != count:
                return None
            parts.append(f"{probe} {count:+d} {'entry' if abs(count) == 1 else 'entries'}")
        else:
            if old == new:
                return None
            parts.append(f"{probe} changed")
        # Entries are compared field by field afterwards; here only the kind of change counts.
    return ", ".join(parts)


def stores_text(change: dict[str, int | None]) -> str:
    """'product +1 entry, stock changed'."""
    return ", ".join(f"{probe} {count:+d} {'entry' if abs(count) == 1 else 'entries'}" if count is not None
                     else f"{probe} changed" for probe, count in change.items())


class DataWatch:
    """Reads the stored data after every step of a run.

    It records what each step stored (the website run's storing steps become the parts of the exact memory). In an
    app run it follows the website's storing steps (`parts`, in order): part k is done when the app has made that
    part's change since part k-1 was done, and the run ends when every part is done. A task that makes a thing and
    then changes it (add a torrent, then set its share ratio) is therefore not ended after the first step: the
    website's net change alone (one more torrent) would have ended it there (2026-12-07). Without parts (a website
    run that did not record what each step stored), the net change (`wanted`) decides, as before."""

    def __init__(self, read: Any, before: dict[str, Any], wanted: dict[str, int | None] | None = None,
                 parts: list[dict[str, int | None]] | None = None) -> None:
        self._read = read
        self.before = before
        self.last = before
        self.wanted = wanted or {}
        self.parts = [dict(part) for part in parts or [] if part]
        self.done = 0  # parts of the website's change the app has made, in order
        self._stage = before  # the stored data when the last part was done

    def read_now(self) -> dict[str, Any] | None:
        """The stored data now, without moving the watch on (None when it cannot be read)."""
        try:
            return self._read()
        except EnvError:
            return None

    def after_step(self) -> tuple[dict[str, int | None] | None, str | None]:
        """(what this step stored, why the run ends now or None). A failed reading gives (None, None)."""
        try:
            now = self._read()
        except EnvError:
            return None, None
        stored = website_change(self.last, now)
        self.last = now
        if not self.parts:
            return stored, change_made(self.wanted, self.before, now)
        while self.done < len(self.parts) and change_made(self.parts[self.done], self._stage, now) is not None:
            # Only the data this part changed moves on: a later part about other data may be made in the same step
            # (a product and its stock entry saved at once), and is then found in the same reading.
            self._stage = {**self._stage, **{probe: now[probe] for probe in self.parts[self.done] if probe in now}}
            self.done += 1
        if self.done < len(self.parts):
            return stored, None
        return stored, "; ".join(stores_text(part) for part in self.parts)


def reference_parts(steps: Any) -> list[dict[str, int | None]]:
    """What each storing step of the website run stored, in order (step records with `stored`)."""
    return [dict(step.stored) for step in steps if getattr(step, "stored", None)]
