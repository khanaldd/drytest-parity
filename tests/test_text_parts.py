"""Parts of a text that can be tapped although the text as a whole cannot (android_parse.with_text_parts)."""
from __future__ import annotations

from parity.drivers.android_parse import with_beyond, with_text_parts
from parity.models import Observation, UiElement

BOXES = "[42,1246][310,1300]\tBuy milk\n[42,1301][312,1355]\tBuy eggs\n[42,1356][330,1410]\tBuy bread\n"


def card(*elements: UiElement) -> Observation:
    return Observation("android", "deck/.EditActivity", "deck", elements, "Buy milk Buy eggs Buy bread")


SAVE = UiElement(id=0, role="button", name="Save", bounds=(960, 120, 1060, 220))


def test_the_boxes_of_a_card_are_listed_as_controls_of_their_own():
    seen = with_text_parts(card(SAVE), BOXES)
    assert [(e.id, e.role, e.name, e.actions) for e in seen.elements[1:]] == [
        (1, "clickable", "Buy milk", ("click",)), (2, "clickable", "Buy eggs", ("click",)), (3, "clickable", "Buy bread", ("click",))]
    assert seen.elements[2].bounds == (42, 1301, 312, 1355) and seen.elements[2].in_text and not seen.elements[0].in_text


def test_a_part_that_is_a_control_already_is_not_listed_twice_and_the_same_words_elsewhere_are():
    link = UiElement(id=0, role="button", name="Buy milk", bounds=(0, 1200, 1080, 1320))
    assert [e.name for e in with_text_parts(card(link), BOXES).elements] == ["Buy milk", "Buy eggs", "Buy bread"]
    twice = with_text_parts(card(), "[0,100][200,150]\tDetails\n[0,300][200,350]\tDetails\n")
    assert [e.bounds[1] for e in twice.elements] == [100, 300]


def test_lines_that_say_nothing_change_nothing():
    seen = card(SAVE)
    for lines in ("", "\n", "[1,1][1,1]\tnothing to tap\n", "[0,0][10,10]\t \n", "nonsense\n"):
        assert with_text_parts(seen, lines) is seen


def test_what_is_out_of_view_is_numbered_after_the_parts():
    seen = with_beyond(with_text_parts(card(SAVE), BOXES), "N\tdown\tandroid.widget.Button\tce\tCamera\t\t\t\t\n")
    assert [(e.id, e.name, e.beyond) for e in seen.elements][-2:] == [(3, "Buy bread", ""), (4, "Camera", "down")]
