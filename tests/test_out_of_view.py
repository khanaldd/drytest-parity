"""What a scrolling area holds out of view, and the words that are only drawn (android_parse.with_beyond, android_look)."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from parity.drivers.android_look import ScreenWords, with_words, wordless
from parity.drivers.android_parse import with_beyond
from parity.loop import _hidden
from parity.models import Action, Observation, UiElement
from parity.policy import validate_action


def screen(*elements: UiElement, **more: object) -> Observation:
    return Observation("android", "app/.Main", "app", elements, "Release planning", **more)  # type: ignore[arg-type]


def button(number: int, name: str, box: tuple[int, int, int, int] = (0, 0, 100, 100)) -> UiElement:
    return UiElement(id=number, role="button", name=name, bounds=box)


def part(way: str, cls: str, flags: str, text: str = "", desc: str = "", hint: str = "", rid: str = "", inner: str = "") -> str:
    return "\t".join(("N", way, cls, flags, text, desc, hint, rid, inner))


BAR = "\n".join((
    "A\t[0,0][1080,2000]\tf\tandroidx.core.widget.NestedScrollView",
    "A\t[200,2100][900,2300]\tf\tandroid.widget.HorizontalScrollView",
    part("down", "android.widget.TextView", "e", text="Decimal places"),
    part("right", "android.widget.ImageButton", "ce", rid="org.app:id/btn_nav_milestones"),
    part("down", "android.widget.EditText", "cetf", text="2", hint="Price"),
    part("down", "android.view.View", "ce"),
    part("down", "android.widget.Switch", "ckxe", text="Private"),
)) + "\n"


def test_controls_out_of_view_are_listed_with_the_way_to_them():
    seen = with_beyond(screen(button(0, "btn nav issues")), BAR)
    assert [(e.id, e.role, e.name, e.beyond, e.value, e.checked) for e in seen.elements[1:]] == [
        (1, "button", "btn nav milestones", "right", "", None), (2, "textbox", "Price", "down", "2", None),
        (3, "switch", "Private", "down", "", True)]
    assert seen.text_beyond == "Decimal places" and seen.scroll == "there is more below"
    text = seen.render()
    assert text.index("btn nav issues") < text.index("out of view (use their numbers") < text.index("btn nav milestones")
    assert '[1] button "btn nav milestones" (further right)' in text and "text out of view: Decimal places" in text


def test_the_number_of_a_part_is_its_line_in_the_helpers_list():
    """The helper counts every line; one that is not shown to the agent still counts."""
    seen = with_beyond(screen(), BAR)
    assert [e.place for e in seen.elements] == [(1, ""), (2, "2"), (4, "Private")]


def test_the_agent_can_choose_a_control_out_of_view():
    seen = with_beyond(screen(button(0, "btn nav issues")), BAR)
    validate_action(Action(type="click", intent="Open milestones", element=1), seen)
    validate_action(Action(type="type", intent="Set the price", element=2, text="4.50"), seen)


def test_a_screen_without_scrolling_areas_reads_as_before():
    seen = screen(button(0, "Save"))
    assert with_beyond(seen, "") is seen
    assert with_beyond(seen, "A\t[0,0][1080,2000]\t\tandroid.webkit.WebView\n") is seen
    assert "out of view" not in seen.render() and seen.elements[0].signature() == ("button", "Save", "", True, None)


@pytest.mark.parametrize("ways,told", [("f", "more below"), ("b", "nothing more below"), ("fb", "above and below"), ("", "")])
def test_the_end_of_a_list_is_told(ways: str, told: str):
    seen = with_beyond(screen(button(0, "Save")), f"A\t[0,0][1080,2000]\t{ways}\tRecyclerView\n")
    assert told in seen.scroll and bool(seen.scroll) == bool(told)


def test_scrolling_counts_as_a_change_when_only_the_part_out_of_view_moved():
    one = with_beyond(screen(), part("down", "android.widget.Button", "ce", text="Save") + "\n")
    two = with_beyond(screen(), part("up", "android.widget.Button", "ce", text="Save") + "\n")
    assert one.fingerprint() != two.fingerprint()


def test_a_broken_line_is_left_out():
    seen = with_beyond(screen(), "N\tdown\tandroid.widget.Button\nnonsense\n" + part("down", "android.widget.Button", "ce", text="Save"))
    assert [(e.name, e.place) for e in seen.elements] == [("Save", (1, "Save"))]


# ----- words that are only drawn -----

FIELD = UiElement(id=0, role="clickable", name="", bounds=(40, 480, 1040, 620), where="no label; top centre")
ICON = UiElement(id=1, role="button", name="", bounds=(900, 2200, 1040, 2340), where="no label; bottom right")


def test_words_drawn_on_a_control_without_a_label_become_a_remark():
    seen = screen(FIELD, ICON, button(2, "Create", (800, 2200, 1040, 2300)))
    controls = wordless(seen, (1080, 2400))
    assert [e.id for e in controls] == [0]  # an icon has no words, and a named control needs none
    told = with_words(seen, controls, [("o", (60, 520, 90, 560)), ("Start date*", (175, 520, 400, 560)), ("End date", (175, 700, 390, 745))])
    assert told.elements[0].where == 'no label; top centre; the picture shows on it: "Start date*"'
    assert told.elements[0].name == "" and told.fingerprint() == seen.fingerprint()
    assert with_words(seen, controls, []) is seen


class FakeReader:
    def __init__(self, lines: str) -> None:
        self.stdin, self.stdout, self.killed = io.StringIO(), io.StringIO(lines), False

    def wait(self, timeout: float) -> int:
        return 0

    def kill(self) -> None:
        self.killed = True


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("parity.drivers.android_look.os.name", "nt", raising=False)
    monkeypatch.delenv("PARITY_SCREEN_WORDS", raising=False)


def test_the_words_of_a_picture(windows: None):
    answer = json.dumps({"lines": [["Start date*", 1, 2, 3, 4]]})
    words = ScreenWords(lambda *a, **k: FakeReader(f"ready en-US\n{answer}\n"))
    assert words.read(Path("a.png")) == [("Start date*", (1, 2, 3, 4))] and words.pictures == 1


@pytest.mark.parametrize("said", ["", "none\n", "ready en-US\n", "ready en-US\nnot json\n"])
def test_a_reader_that_fails_is_not_asked_again(windows: None, said: str):
    started = []
    words = ScreenWords(lambda *a, **k: started.append(1) or FakeReader(said))
    assert words.read(Path("a.png")) == [] and not words.works
    assert words.read(Path("b.png")) == [] and len(started) == 1


def test_it_can_be_switched_off(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PARITY_SCREEN_WORDS", "0")
    assert not ScreenWords().works


def test_a_secret_out_of_view_or_only_drawn_is_blanked_out():
    seen = with_words(screen(FIELD), [FIELD], [("key s3cret", (175, 520, 400, 560))])
    seen = with_beyond(seen, "\n".join((part("down", "android.widget.TextView", "e", text="s3cret"),
                                        part("down", "android.widget.EditText", "cet", text="s3cret", hint="Token"))))
    assert seen.render().count("s3cret") == 3
    assert "s3cret" not in _hidden(seen, lambda text: text.replace("s3cret", "<<key>>")).render()
