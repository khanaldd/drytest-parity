"""Shared test doubles."""

from __future__ import annotations

from parity.errors import ActionError
from parity.models import Action, Observation, UiElement


def element(element_id: int, role: str, name: str, **kwargs) -> UiElement:
    if role == "textbox" and "actions" not in kwargs:
        kwargs["actions"] = ("type", "click")
    return UiElement(id=element_id, role=role, name=name, **kwargs)


def screen(location: str, *elements: UiElement, text: str = "", can_scroll: bool = True) -> Observation:
    return Observation(platform="web", location=location, title="", elements=tuple(elements), text=text,
                       can_scroll=can_scroll)


class FakeDriver:
    """A tiny in-memory app: a form with a title field and a Save button.

    Typing into the title changes the screen. Save moves to a 'saved' screen only
    if a title was entered. 'Broken' always raises. 'Dead' does nothing.
    """

    platform = "web"

    def __init__(self, crash_on_save: bool = False) -> None:
        self.title = ""
        self.saved = False
        self.crash_on_save = crash_on_save
        self.crashed = False
        self.actions: list[Action] = []
        self.closed = False

    def open(self) -> None:
        return None

    def observe(self) -> Observation:
        if self.saved:
            return screen("/saved", element(0, "link", "Home"), text=f"Saved: {self.title}")
        return screen(
            "/form",
            element(0, "textbox", "Title", value=self.title),
            element(1, "button", "Save"),
            element(2, "button", "Broken"),
            element(3, "button", "Dead"),
            element(4, "button", "Locked", enabled=False),
        )

    def act(self, action: Action, observation: Observation) -> None:
        self.actions.append(action)
        target = observation.element(action.element)
        name = target.name if target else None
        if name == "Broken":
            raise ActionError("the element is covered by another element")
        if action.type == "type" and name == "Title":
            self.title = action.text or ""
        elif action.type == "click" and name == "Save":
            if self.crash_on_save:
                self.crashed = True
            elif self.title:
                self.saved = True

    def crash_report(self) -> str | None:
        return "FATAL EXCEPTION: main" if self.crashed else None

    def versions(self) -> dict[str, str]:
        return {"app": "fake 1.0"}

    def close(self) -> None:
        self.closed = True
