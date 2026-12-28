"""Controls behind a bar the app draws over them: Android lists them, a tap on them goes to the bar."""
from parity.drivers.android_parse import parse_hierarchy

PKG = "com.example.app"


def node(bounds, *children, text="", order=0, click=False, cls="android.view.ViewGroup", **flags):
    extra = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in flags.items())
    return (f'<node class="{cls}" package="{PKG}" text="{text}" bounds="{bounds}" drawing-order="{order}" '
            f'enabled="{flags.pop("on", "true")}" clickable="{str(click).lower()}" {extra}>{"".join(children)}</node>')


def screen(*children):
    return parse_hierarchy('<hierarchy rotation="0">' + node("[0,0][1080,2400]", *children) + "</hierarchy>", PKG)


def tempo(content_order=1, bar_order=2):
    """Tempo's Library: the title and "See all" of the playlists lie behind the bottom bar (sub-b, 2026-12-21)."""
    content = node("[0,210][1080,2400]",
                   node("[921,1490][1038,1540]", text="See all", click=True, order=1),
                   node("[42,1610][494,2200]", text="Tessa Wren", click=True, order=2),
                   node("[42,2260][900,2330]", text="Playlists", click=True, order=3),
                   node("[921,2262][1038,2310]", text="See all", click=True, order=4), order=content_order)
    bar = node("[0,2127][1080,2400]",
               node("[42,2127][402,2337]", text="Home", click=True, order=1),
               node("[402,2127][678,2337]", text="Library", order=2),  # the tab that is open takes no tap
               node("[678,2127][1080,2337]", text="Download", click=True, order=3), order=bar_order)
    return screen(content, bar)


def test_a_control_behind_the_bottom_bar_is_not_offered():
    names = [e.name for e in tempo().elements]
    assert names == ["See all", "Tessa Wren", "Home", "Download"]  # partly covered stays: its free part takes the tap
    assert [e.id for e in tempo().elements] == [0, 1, 2, 3]


def test_the_checks_still_see_the_hidden_names():
    assert "Playlists" in tempo().groups


def test_nothing_is_hidden_without_a_known_drawing_order():
    assert len(tempo(0, 0).elements) == 6  # Flutter and Compose report 0 everywhere


def test_what_is_drawn_first_hides_nothing():
    assert len(tempo(content_order=2, bar_order=1).elements) == 6


def test_a_button_floating_over_a_small_control_hides_it_and_a_large_plain_layer_does_not():
    under = node("[900,2000][960,2060]", text="Star", click=True, order=1)
    button = node("[850,1950][1010,2110]", text="Add", click=True, order=2)
    assert [e.name for e in screen(under, button).elements] == ["Add"]
    layer = node("[0,0][1080,2400]", node("[0,0][500,200]", text="A", click=True, order=1),
                 node("[500,0][1080,200]", text="B", click=True, order=2), order=2)
    assert [e.name for e in screen(under, layer).elements] == ["Star", "A", "B"]


def test_the_field_being_typed_into_stays():
    field = node("[42,2200][1038,2300]", text="Note", click=True, order=1, cls="android.widget.EditText", focused="true")
    bar = node("[0,2127][1080,2400]", node("[0,2127][540,2337]", text="Home", click=True, order=1),
               node("[540,2127][1080,2337]", text="More", click=True, order=2), order=2)
    assert "textbox" in [e.role for e in screen(field, bar).elements]
