"""The interface both platforms implement. The loop never knows which one it is driving."""

from __future__ import annotations

from typing import Protocol

from ..models import Action, Observation


class Driver(Protocol):
    platform: str

    def open(self) -> None:
        """Start a fresh session at the journey's starting point."""
        ...

    def observe(self) -> Observation:
        """Return the current screen once it has stopped changing."""
        ...

    def act(self, action: Action, observation: Observation) -> None:
        """Carry out one validated action. Raises ActionError if it cannot be performed."""
        ...

    def crash_report(self) -> str | None:
        """Text describing a crash of the app under test, or None."""
        ...

    def versions(self) -> dict[str, str]:
        """Versions of what is being driven, recorded with every run."""
        ...

    def close(self) -> None: ...
