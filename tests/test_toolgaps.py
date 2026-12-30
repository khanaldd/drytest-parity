"""Gaps found on the first full run: pressing keys, scrolling inside a page area, signing in again before a
journey that ends the login."""

import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from helpers import FakeDriver, element, screen
from test_android import FakeAdb, driver_with

from parity.config import Limits, load_config
from parity.errors import ConfigError, EnvError
from parity.loop import run_steps
from parity.models import COMPLETED, PRESS_KEYS, Action, RunRecord, StepRecord
from parity.policy import ScriptedPolicy, parse_decision, validate_action
from parity.prompts import SYSTEM_PROMPT
from parity.replay import replay_script

ROOT = Path(__file__).resolve().parents[1]
LIMITS = Limits(6, 3, 0)


# ----- press -----


def decision(**overrides):
    base = {"intent": "turn the page", "action": "press", "element": -1, "text": "ArrowRight", "submit": False,
            "direction": "none", "reason": ""}
    base.update(overrides)
    return json.dumps(base)


def test_a_press_decision_is_parsed_and_checked():
    action = parse_decision(decision())
    assert (action.type, action.text, action.element) == ("press", "ArrowRight", None)
    assert action.summary() == "press ArrowRight"
    validate_action(action, screen("/r", element(0, "link", "x")))
    for bad in ("F13", "", "arrowright"):
        with pytest.raises(ValueError, match="'press' needs a key name"):
            validate_action(parse_decision(decision(text=bad)), screen("/r"))
    with pytest.raises(ValueError, match="does not take an element"):
        validate_action(Action("press", "i", element=0, text="Enter"), screen("/r", element(0, "link", "x")))


def test_the_prompt_tells_the_agent_about_press():
    assert "press" in SYSTEM_PROMPT and "ArrowRight" in SYSTEM_PROMPT and "PageDown" in SYSTEM_PROMPT


class PagedReader(FakeDriver):
    """A reader that changes page only when a key is pressed."""

    def __init__(self):
        super().__init__()
        self.page = 1

    def observe(self):
        return screen(f"/read/{self.page}", element(0, "link", "Back"), text=f"page {self.page} of 3")

    def act(self, action, observation):
        if action.type == "press" and action.text == "ArrowRight":
            self.page = min(3, self.page + 1)


def test_a_fixed_script_and_a_replay_can_press_keys():
    reader = PagedReader()
    policy = ScriptedPolicy([{"action": "press", "text": "ArrowRight"}, {"action": "press", "text": "ArrowRight"}])
    result = run_steps(driver=reader, policy=policy, goal="g", hints=[], limits=LIMITS, log=lambda _l: None)
    assert result.status == COMPLETED and reader.page == 3
    assert [s.describe() for s in result.steps[:2]] == ["Scripted step 1 [press ArrowRight]",
                                                        "Scripted step 2 [press ArrowRight]"]
    run = RunRecord(journey_id="j", platform="web", goal="g", params={}, policy="x", steps=result.steps)
    assert replay_script(run)[0] == {"action": "press", "intent": "Scripted step 1", "text": "ArrowRight"}


def test_android_presses_a_key_with_its_key_code():
    fake = FakeAdb(replies={"getprop sys.boot_completed": "1"})
    driver = driver_with(fake, reset="none")
    driver.act(Action("press", "next page", text="PageDown"), screen("x"))
    assert f"input keyevent {PRESS_KEYS['PageDown']}" in fake.shell_commands()
    with pytest.raises(Exception, match="unknown key"):
        driver.act(Action("press", "x", text="F13"), screen("x"))


# ----- scrolling inside a page area (a real headless browser) -----

_PAGE = (
    '<html><body style="margin:0">'
    '<div id="article" style="height:200px;width:400px;overflow-y:auto"><div style="height:2000px">long article</div></div>'
    "</body></html>"
)


def _browser_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    playwright = sync_api.sync_playwright().start()
    try:
        browser = playwright.chromium.launch()
    except Exception as exc:  # noqa: BLE001 - no browser installed here
        playwright.stop()
        pytest.skip(f"no Chromium: {exc}")
    return playwright, browser, browser.new_page(viewport={"width": 800, "height": 600})


def test_scrolling_moves_an_area_inside_the_page_when_the_page_itself_does_not_scroll():
    from parity.drivers.web import WebDriver

    playwright, browser, page = _browser_page()
    try:
        page.set_content(_PAGE)
        WebDriver._scroll(None, page, 700)
        assert page.evaluate("document.getElementById('article').scrollTop") == 700
        WebDriver._scroll(None, page, -300)
        assert page.evaluate("document.getElementById('article').scrollTop") == 400
        page.set_content("<html><body style='height:3000px'>tall page</body></html>")
        WebDriver._scroll(None, page, 700)
        assert page.evaluate("document.scrollingElement.scrollTop") == 700  # the page itself still scrolls
    finally:
        browser.close()
        playwright.stop()


def test_pressing_a_key_in_the_browser_reaches_the_page():
    from parity.drivers.web import WebDriver

    playwright, browser, page = _browser_page()
    try:
        page.set_content("<html><body><script>window.keys=[];addEventListener('keydown',e=>keys.push(e.key))</script>"
                         "</body></html>")
        driver = WebDriver("http://x")
        driver._page = page
        driver.act(Action("press", "turn", text="ArrowRight"), screen("x"))
        assert page.evaluate("window.keys") == ["ArrowRight"]
    finally:
        browser.close()
        playwright.stop()


# ----- fresh_login -----


def _hosted_copy(tmp_path, journey_extra):
    target = tmp_path / "cfg"
    shutil.copytree(ROOT / "tests" / "data" / "github", target)
    path = target / "journeys.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('id = "create-issue"\n', 'id = "create-issue"\n' + journey_extra, 1), encoding="utf-8")
    return target


def test_fresh_login_is_a_journey_option_for_hosted_sites_only(tmp_path):
    config = load_config(_hosted_copy(tmp_path, "fresh_login = true\n"))
    assert config.journey("create-issue").fresh_login is True
    assert config.journey("create-repo").fresh_login is False
    local = tmp_path / "gitea"
    shutil.copytree(ROOT / "config" / "gitea", local)
    path = local / "journeys.toml"
    path.write_text(path.read_text(encoding="utf-8").replace('id = "star-repo"\n', 'id = "star-repo"\nfresh_login = true\n'),
                    encoding="utf-8")
    with pytest.raises(ConfigError, match="fresh_login is for hosted"):
        load_config(local)


def test_a_fresh_login_journey_signs_in_again_before_every_website_run(tmp_path, monkeypatch):
    from parity import orchestrator
    from parity.orchestrator import App

    monkeypatch.setenv("PARITY_GITHUB_TOKEN", "ghp-test-token-123")
    config = load_config(ROOT / "tests" / "data" / "github")
    journey = replace(config.journey("create-issue"), fresh_login=True, expect=())
    other = replace(config.journey("comment-issue"), expect=())
    app = App(tmp_path, config, lambda _line: None)
    app.sign_in_policy = "manual"
    order: list[str] = []
    monkeypatch.setattr(orchestrator, "setup", lambda _app, platform, policy: order.append(f"setup {platform} {policy}"))

    def fake_run(_app, j, platform, policy, guide, evidence=None, make_policy=None):
        order.append(f"run {j.id}")
        return RunRecord(journey_id=j.id, platform=platform, goal="g", params={}, policy="x", status=COMPLETED,
                         steps=[StepRecord(1, "s", {"type": "click"}, None, "/")],
                         state_before={"p": {"status": 200, "data": []}}, state_after={"p": {"status": 200, "data": [1]}})

    monkeypatch.setattr(orchestrator, "run_journey", fake_run)
    monkeypatch.setattr(app, "preflight", lambda _kind: None)
    orchestrator.learn(app, (journey, other), "scripted", confirm=2)
    assert order == ["setup web manual", "run create-issue", "setup web manual", "run create-issue",
                     "run comment-issue", "run comment-issue"]


# ----- a saved website login that has expired must not pass as signed in -----


def test_a_sign_in_page_address_is_recognised():
    from parity.orchestrator import looks_like_login_page

    for page in ("/login", "/login/", "/login?redirect=%2Fdashboard", "/user/login", "/auth/sign_in", "/users/sign_in",
                 "/signin", "/accounts/login/", "/account/Login"):
        assert looks_like_login_page(page), page
    for page in ("/", "/home", "/bookmarks", "/dashboard", "/series/1", "/settings/profile", "/blogin"):
        assert not looks_like_login_page(page), page


def test_a_saved_login_that_lands_on_the_sign_in_page_is_not_signed_in():
    from parity.errors import EnvError
    from parity.config import SetupJourney
    from parity.orchestrator import _verify_setup

    class Driver:
        def observe(self):
            return screen("/login?redirect=%2Fdashboard", element(0, "button", "SIGN IN"))

    item = SetupJourney(id="web-login", platform="web", goal="g", start_path="/", verify_present=None,
                        verify_absent="Login")  # the wrong word: it is not on the page
    with pytest.raises(EnvError, match="shows its sign-in page"):
        _verify_setup(item, Driver())


# ----- scroll position: scrolling changes the screen even when the elements stay the same -----


def test_scrolling_changes_the_screen_even_when_the_elements_do_not():
    from parity.models import Observation

    top = Observation("web", "/a", "t", (element(0, "link", "x"),), "same text", scroll="page at the top")
    middle = Observation("web", "/a", "t", (element(0, "link", "x"),), "same text", scroll="page at 45%")
    assert top.fingerprint() != middle.fingerprint()
    assert "scroll position: page at 45%" in middle.render()
    assert "scroll position" not in screen("/a", element(0, "link", "x")).render()  # nothing scrolls: no line


def test_the_browser_reports_how_far_a_page_area_is_scrolled():
    from parity.drivers.web import _SCROLL_POSITION_JS, WebDriver

    playwright, browser, page = _browser_page()
    try:
        page.set_content(_PAGE)
        assert page.evaluate(_SCROLL_POSITION_JS) == "area at the top"
        WebDriver._scroll(None, page, 900)
        assert page.evaluate(_SCROLL_POSITION_JS) == "area at 50%"
        WebDriver._scroll(None, page, 5000)
        assert page.evaluate(_SCROLL_POSITION_JS) == "area at the end"
        page.set_content("<html><body>short</body></html>")
        assert page.evaluate(_SCROLL_POSITION_JS) == ""
    finally:
        browser.close()
        playwright.stop()


# ----- cards without a link or button role, and links that a normal click cannot reach -----

_CARDS = (
    "<html><body>"
    "<div id='card' style='cursor:pointer;width:200px;height:60px' onclick=\"document.title='card opened'\">"
    "Seed book <span style='cursor:pointer'>by Parity Author</span></div>"
    "<a href='#x' id='link' style='cursor:pointer'>Real link</a>"
    "<div style='cursor:pointer'><a href='#y'>Link inside a pointer box</a></div>"
    "<div id='plain'>Plain text with no pointer</div>"
    "</body></html>"
)


def test_a_card_with_a_pointer_cursor_is_listed_once_as_clickable():
    from parity.drivers.web import _ATTR, _COLLECT_JS

    playwright, browser, page = _browser_page()
    try:
        page.set_content(_CARDS)
        data = page.evaluate(_COLLECT_JS, [_ATTR, 250, []])
        listed = [(e["role"], e["name"]) for e in data["elements"]]
        assert ("clickable", "Seed book by Parity Author") in listed  # the card, once: its inner span is not listed
        assert sum(1 for role, name in listed if "Seed book" in name or "Parity Author" in name) == 1
        assert ("link", "Real link") in listed and not any(name == "Real link" for role, name in listed if role == "clickable")
        assert ("link", "Link inside a pointer box") in listed  # the link is already listed; its box adds nothing
        assert not any("Plain text" in name for _role, name in listed)
        card = next(e for e in data["elements"] if e["role"] == "clickable")
        assert card["actions"] == ["click"]
        page.locator(f'[{_ATTR}="{card["id"]}"]').click()
        assert page.title() == "card opened"
    finally:
        browser.close()
        playwright.stop()


def test_a_click_that_is_blocked_falls_back_to_the_elements_own_click():
    from parity.drivers.web import WebDriver
    from parity.models import UiElement

    playwright, browser, page = _browser_page()
    try:
        # A transparent layer covers the link, so a normal click waits for it to go away and times out.
        page.set_content(
            "<html><body><a id='go' href='#' onclick=\"document.title='clicked';return false\">Go</a>"
            "<div style='position:fixed;inset:0;background:transparent'></div></body></html>")
        stub = type("Stub", (), {"_pw_error": sync_error()})()
        locator = page.locator("#go")
        WebDriver._click(stub, locator, UiElement(0, "link", "Go"))
        assert page.title() == "clicked"
        # A control that does not exist is still an error, not a silent success.
        with pytest.raises(stub._pw_error):
            WebDriver._click(stub, page.locator("#missing"), UiElement(1, "link", "Missing"))
    finally:
        browser.close()
        playwright.stop()


def sync_error():
    from playwright.sync_api import Error

    return Error


def test_a_styled_checkbox_is_ticked_and_never_clicks_what_lies_on_top_of_it():
    from parity.drivers.web import WebDriver
    from parity.models import UiElement

    playwright, browser, page = _browser_page()
    page.set_default_timeout(2000)  # the normal click waits this long before the fallbacks
    try:
        stub = type("Stub", (), {"_pw_error": sync_error()})()
        # Covered by its own label (a styled checkbox): the forced click on that spot reaches the label.
        page.set_content(
            "<html><body><div style='position:relative;padding:20px'>"
            "<input type='checkbox' id='own' style='position:absolute;left:20px;top:20px;opacity:0;z-index:-1'>"
            "<label for='own' style='display:inline-block;width:200px;height:30px'>Never overdue</label>"
            "</div></body></html>")
        WebDriver._click(stub, page.locator("#own"), UiElement(0, "checkbox", "Never overdue"))
        assert page.locator("#own").is_checked()
        # Grocy, 2026-12-07: a link lies on the checkbox's spot. The forced click would follow the link; the
        # checkbox's own click ticks it and leaves the page where it is.
        page.set_content(
            "<html><body><a id='cal' href='#calendar' style='position:fixed;left:0;top:0;width:300px;height:300px;"
            "z-index:5'>Calendar</a><input type='checkbox' id='never' style='position:absolute;left:40px;top:40px;"
            "opacity:0'><label for='never' style='position:absolute;left:400px;top:40px'>Never overdue</label>"
            "</body></html>")
        WebDriver._click(stub, page.locator("#never"), UiElement(1, "checkbox", "Never overdue"))
        assert page.locator("#never").is_checked() and not page.url.endswith("#calendar")
    finally:
        browser.close()
        playwright.stop()


# ----- an app that starts a journey signed out can sign itself in again -----


def test_the_prompt_carries_the_sign_in_block_only_when_there_is_one():
    from parity.policy import DecisionContext
    from parity.prompts import build_user_prompt

    base = dict(goal="read it", platform="android", observation=screen("x"), history=[], hints=[], feedback="f",
                step_index=0, max_steps=5)
    with_block = build_user_prompt(DecisionContext(**base, signin="Enter the server 'http://x' and the token <<token>>."))
    assert "SIGN-IN (only if the application shows it is signed out)\nEnter the server 'http://x' and the token <<token>>." in with_block
    assert "SIGN-IN" not in build_user_prompt(DecisionContext(**base))
    assert "SIGN-IN block" in SYSTEM_PROMPT and "Never use it otherwise" in SYSTEM_PROMPT


def test_only_an_app_journey_gets_the_sign_in_text(tmp_path):
    from parity.orchestrator import App, _signin_text

    app = App(tmp_path, load_config(ROOT / "config" / "gitea"), lambda _line: None)
    text = _signin_text(app, "android", {"android_host": "10.0.2.2:3000", "token": "t", "username": "u", "password": "p",
                                         "email": "e", "owner": "o", "web_url": "w", "run_tag": "r"})
    assert text.startswith("Connect this app to a Gitea server") and "10.0.2.2:3000" in text and "\n" not in text
    assert _signin_text(app, "web", {}) == ""


# ----- a secret typed into a field that is not a password field never reaches the LLM or the evidence -----


def test_a_long_secret_is_blanked_even_when_the_screen_shows_only_its_start():
    from parity.secretvalues import hide_secrets

    token = "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiJ9" + "x" * 900
    shown = 'textbox "Valid API Key" value="' + token[:119] + '…"'
    hidden = hide_secrets(shown, [token])
    assert token[:12] not in hidden and hidden == 'textbox "Valid API Key" value="********…"'
    assert hide_secrets("the token is " + token + ".", [token]) == "the token is ********."
    assert hide_secrets("password secret12 here", ["secret12"]) == "password ******** here"
    # A short secret is only blanked where it appears whole; ordinary text is left alone.
    assert hide_secrets("eyJ0eXAiOiJK is a common start", ["short-secret"]) == "eyJ0eXAiOiJK is a common start"


def test_the_policy_reads_the_screen_with_the_secret_blanked():
    from parity.loop import run_steps
    from parity.config import Limits
    from parity.models import Action, Observation, UiElement
    from parity.secretvalues import hide_secrets

    token = "tok-" + "abcdefghij" * 10
    seen = []

    class Driver:
        platform = "android"

        def observe(self):
            return Observation("android", "app/.Main", "app",
                               (UiElement(0, "textbox", "Valid API Key", value=token[:60] + "…"),), "Key: " + token)

        def act(self, action, observation):
            pass

    class Policy:
        def next_action(self, ctx):
            seen.append(ctx.observation.render())
            return Action("done", "finished")

    run_steps(driver=Driver(), policy=Policy(), goal="g", hints=[], limits=Limits(max_steps=3, max_stall=3, decision_retries=0), log=lambda _m: None,
              hide=lambda text: hide_secrets(text, [token]))
    assert seen and token[:12] not in seen[0] and "********" in seen[0]


# ----- an app run signs in after its test data exists, as the website reads the server's current data -----


def _journey_fakes(app, monkeypatch, order, *, sign_in_fails=False):
    from parity import orchestrator
    from parity.models import Action, Observation, UiElement

    monkeypatch.setattr(app, "run_fixtures", lambda _j, _v, _t, kind, *_a: order.append(kind))
    monkeypatch.setattr(orchestrator, "_capture", lambda *_a: order.append("read state") or {})
    monkeypatch.setattr(orchestrator, "_settled_state", lambda *_a: {})

    def sign_in(_app, platform, policy):
        order.append(f"sign in {platform}")
        if sign_in_fails:
            raise EnvError("setup 'android-login' ended as 'gave_up': 401")

    monkeypatch.setattr(orchestrator, "setup", sign_in)

    class Driver:
        platform = "android"

        def open(self):
            order.append("open app")

        def versions(self):
            return {}

        def observe(self):
            return Observation("android", "app/.Main", "app", (UiElement(0, "button", "OK"),), "")

        def act(self, action, observation):
            pass

        def crash_report(self):
            return None

        def close(self):
            pass

    class Policy:
        name = "fake"

        def next_action(self, ctx):
            return Action("done", "finished")

        def usage(self):
            return {}

    monkeypatch.setattr(app, "make_driver", lambda *_a, **_k: Driver())
    monkeypatch.setattr(app, "make_policy", lambda *_a, **_k: Policy())


def test_an_app_journey_signs_in_again_after_its_test_data_is_made(tmp_path, monkeypatch):
    from parity.orchestrator import App, run_journey

    monkeypatch.setenv("PARITY_GITHUB_TOKEN", "ghp-test-token-123")
    config = load_config(ROOT / "tests" / "data" / "github")
    assert config.service.android.sign_in_per_journey is True  # the default for a hosted site
    assert load_config(ROOT / "config" / "gitea").service.android.sign_in_per_journey is False
    app = App(tmp_path, config, lambda _line: None)
    order: list[str] = []
    _journey_fakes(app, monkeypatch, order)
    run = run_journey(app, config.journey("create-issue"), "android", "scripted", None)
    assert run.status == COMPLETED
    assert order == ["prepare", "read state", "sign in android", "open app", "cleanup"]
    order.clear()
    run_journey(app, config.journey("create-issue"), "web", "scripted", None)
    assert order == ["prepare", "read state", "open app", "cleanup"]  # the website reads the server directly


def test_a_second_try_that_would_begin_with_other_data_ends_before_the_app_is_opened(tmp_path, monkeypatch):
    # nextcloud-16039, APK alone, 2026-12-30: the first try had shared the file, the second counted for nothing.
    from parity import orchestrator
    from parity.models import ENV_ERROR

    monkeypatch.setenv("PARITY_GITHUB_TOKEN", "ghp-test-token-123")
    config = load_config(ROOT / "tests" / "data" / "github")
    app = orchestrator.App(tmp_path, config, lambda _line: None)
    order: list[str] = []
    _journey_fakes(app, monkeypatch, order)
    now = {"shares": {"status": 200, "data": [{"label": "one"}, {"label": ""}]}}
    monkeypatch.setattr(orchestrator, "_capture", lambda *_a: now)
    run = orchestrator.run_journey(app, config.journey("create-issue"), "android", "scripted", None,
                                   start={"shares": {"status": 200, "data": [{"label": "one"}]}})
    assert run.status == ENV_ERROR and run.message == orchestrator.DATA_CHANGED and order == ["prepare", "cleanup"]
    order.clear()
    run = orchestrator.run_journey(app, config.journey("create-issue"), "android", "scripted", None, start=now)
    assert run.status == COMPLETED and "open app" in order


def test_a_failed_sign_in_is_an_environment_result_and_does_not_restart_the_device(tmp_path, monkeypatch):
    from parity.models import ENV_ERROR
    from parity.orchestrator import SIGN_IN_FAILED, App, run_journey

    monkeypatch.setenv("PARITY_GITHUB_TOKEN", "ghp-test-token-123")
    config = load_config(ROOT / "tests" / "data" / "github")
    app = App(tmp_path, config, lambda _line: None)
    order: list[str] = []
    _journey_fakes(app, monkeypatch, order, sign_in_fails=True)
    run = run_journey(app, config.journey("create-issue"), "android", "scripted", None)
    assert run.status == ENV_ERROR and run.message.startswith(SIGN_IN_FAILED) and "401" in run.message
    assert order == ["prepare", "read state", "sign in android", "cleanup"]  # the app was never opened


def test_sign_in_per_journey_is_for_hosted_sites_only(tmp_path):
    local = tmp_path / "gitea"
    shutil.copytree(ROOT / "config" / "gitea", local)
    path = local / "service.toml"
    text = path.read_text(encoding="utf-8")
    path.write_bytes(text.replace("[android]\n", "[android]\nsign_in_per_journey = true\n", 1).encode("utf-8"))
    with pytest.raises(ConfigError, match="sign_in_per_journey' is for hosted"):
        load_config(local)


def test_a_page_that_replaces_array_from_is_still_read():
    """qBittorrent's web UI (MooTools) replaces Array.from: Array.from(new Set(...)) then gives [Set]. The page's
    messages must still be read as text (2026-12-06: the observation crashed with 'expected str, dict found')."""
    from parity.drivers.web import WebDriver

    playwright, browser, page = _browser_page()
    try:
        page.set_content(
            "<html><body><script>Array.from = function (item) { return item == null ? [] :"
            " (typeof item.length === 'number' ? Array.prototype.slice.call(item) : [item]); };</script>"
            "<div role='alert'>Torrent added</div><button>Upload</button></body></html>")
        driver = WebDriver("http://x")
        driver._page = page
        observation = driver.observe()
        assert "messages: Torrent added" in observation.text
        assert any(element.name == "Upload" for element in observation.elements)
    finally:
        browser.close()
        playwright.stop()


def test_typing_on_the_website_ends_with_a_key_press_that_opens_suggestions():
    # Grocy's purchase form (2026-12-07): its product suggestions open on a key, and fill() presses none.
    from parity.drivers.web import WebDriver

    playwright, browser, page = _browser_page()
    try:
        page.set_content(
            "<html><body><input id='p' aria-label='Product' onkeyup=\"document.getElementById('s').hidden=false\">"
            "<a id='s' href='#' hidden>Test Product</a></body></html>")
        driver = WebDriver("http://x")
        driver._page = page
        observation = driver.observe()
        field = next(e for e in observation.elements if e.name == "Product")
        driver.act(Action("type", "product", element=field.id, text="Test"), observation)
        assert page.locator("#p").input_value() == "Test" and page.locator("#s").is_visible()
    finally:
        browser.close()
        playwright.stop()


def test_pages_of_other_addresses_are_not_opened_and_the_agent_stays_where_it_was():
    # Piwigo, 2026-12-07: a footer link took the website run to piwigo.org in a new tab, and it never came back.
    from playwright.sync_api import Error

    from parity.drivers.web import WebDriver
    from parity.errors import ActionError

    playwright, browser, page = _browser_page()
    page.set_default_timeout(5000)
    context = page.context
    try:
        home = ("<html><body><h1>Admin</h1><a id='out' href='http://piwigo.example/'>Visit</a>"
                "<a id='tab' href='http://piwigo.example/docs' target='_blank'>Docs</a>"
                "<a id='in' href='/albums'>Albums</a></body></html>")
        context.route("http://service.test/**", lambda route: route.fulfill(
            body=home if route.request.url.endswith("/") else "<html><body><h1>Albums</h1></body></html>",
            content_type="text/html"))
        driver = WebDriver("http://service.test")
        driver._pw_error = Error
        driver._context = context
        driver._page = page
        context.on("page", driver._on_new_page)
        driver._keep_to_the_service(context)
        page.goto("http://service.test/")
        for name in ("Visit", "Docs"):
            observation = driver.observe()
            link = next(e for e in observation.elements if e.name == name)
            with pytest.raises(ActionError, match="not followed: it leads to piwigo.example, outside the service"):
                driver.act(Action("click", name, element=link.id), observation)
            assert driver._page is page and page.url == "http://service.test/" and len(context.pages) == 1
        observation = driver.observe()
        link = next(e for e in observation.elements if e.name == "Albums")
        driver.act(Action("click", "albums", element=link.id), observation)  # the service's own pages still open
        page.wait_for_url("http://service.test/albums")
    finally:
        browser.close()
        playwright.stop()


def test_back_on_the_first_page_stays_on_the_website():
    # WordPress 6.1, 2026-12-24 (wordpress-18123): Back on the front page left the website runs on the tab's empty first page,
    # where nothing leads on; both ended there.
    from playwright.sync_api import Error

    from parity.drivers.web import WebDriver
    from parity.errors import ActionError

    playwright, browser, page = _browser_page()
    page.set_default_timeout(5000)
    try:
        page.context.route("http://service.test/**", lambda route: route.fulfill(
            body="<html><body><h1>Home</h1><a href='/albums'>Albums</a></body></html>", content_type="text/html"))
        driver = WebDriver("http://service.test")
        driver._pw_error = Error
        driver._page = page
        page.goto("http://service.test/")
        for _ in range(2):
            with pytest.raises(ActionError, match="no earlier page to go back to"):
                driver.act(Action("back", "back"), driver.observe())
            assert page.url == "http://service.test/"
        observation = driver.observe()
        driver.act(Action("click", "albums", element=observation.elements[0].id), observation)
        page.wait_for_url("http://service.test/albums")
        driver.act(Action("back", "back"), driver.observe())  # with an earlier page, Back goes there as before
        assert page.url == "http://service.test/"
    finally:
        browser.close()
        playwright.stop()


def test_controls_with_a_script_click_handler_are_listed_but_not_a_whole_page_with_one():
    # Piwigo 16.3.0, 2026-12-07: 'Create a first album' is <a id="btnFirstAlbum"> with no address and no pointer;
    # jQuery gives it its click handler. A page-wide handler (closing menus) must not swallow the page's controls.
    from parity.drivers.web import _CLICK_MARK_JS, WebDriver

    playwright, browser, page = _browser_page()
    context = page.context
    try:
        context.add_init_script(_CLICK_MARK_JS)
        html = ("<html><body><div id='app'><h1>Upload Photos</h1>"
                "<a class='buttonLike' id='first'>Create a first album</a>"
                "<span id='tag'>Holiday</span><div id='plain'>Just text</div>"
                "<div id='card' style='cursor:pointer'>Seed album</div><button>Upload</button></div>"
                "<script>document.getElementById('first').addEventListener('click', () => document.title = 'album');"
                "document.getElementById('tag').addEventListener('click', () => {});"
                "document.getElementById('app').addEventListener('click', () => {});</script></body></html>")
        context.route("http://service.test/**", lambda route: route.fulfill(body=html, content_type="text/html"))
        page.goto("http://service.test/")
        driver = WebDriver("http://service.test")
        driver._page = page
        observation = driver.observe()
        listed = {(e.role, e.name) for e in observation.elements}
        assert ("link", "Create a first album") in listed and ("clickable", "Holiday") in listed
        assert ("clickable", "Seed album") in listed and ("button", "Upload") in listed
        assert not any(name.startswith("Upload Photos") or name == "Just text" for _, name in listed)
        first = next(e for e in observation.elements if e.name == "Create a first album")
        driver.act(Action("click", "first album", element=first.id), observation)
        assert page.title() == "album"
    finally:
        browser.close()
        playwright.stop()


def test_a_photo_in_a_grid_goes_by_the_name_of_its_picture():
    # Immich 1.83, 2026-12-24 (immich-4691): each photo is a box with a script handler, no word in it and a pointer only
    # while the mouse is over it. A box around several photos, or one whose picture has no name, is still not listed.
    from parity.drivers.web import _CLICK_MARK_JS, WebDriver

    playwright, browser, page = _browser_page()
    context = page.context
    try:
        context.add_init_script(_CLICK_MARK_JS)
        size = "style='display:block;width:120px;height:90px'"
        html = (f"<html><body><div id='grid'><div class='p' id='pier'><div><img alt='pier' {size}></div></div>"
                f"<div class='p'><img alt='boats' {size}></div><div class='p'><img alt='' {size}></div></div>"
                "<script>for (const p of document.querySelectorAll('.p, #grid')) p.addEventListener('click', () => {});"
                "document.getElementById('pier').addEventListener('click', () => document.title = 'open');</script></body></html>")
        context.route("http://service.test/**", lambda route: route.fulfill(body=html, content_type="text/html"))
        page.goto("http://service.test/")
        driver = WebDriver("http://service.test")
        driver._page = page
        observation = driver.observe()
        assert [(e.role, e.name) for e in observation.elements] == [("clickable", "pier"), ("clickable", "boats")]
        driver.act(Action("click", "open", element=observation.elements[0].id), observation)
        assert page.title() == "open"
    finally:
        browser.close()
        playwright.stop()


def test_a_form_inside_an_embedded_page_is_read_and_used():
    """grocy opens some forms (unit conversions, recipe ingredients) as a page inside a dialog (an iframe). The
    agent must see and use its fields (2026-12-06: the dialog looked empty and the website run gave up)."""
    from parity.drivers.web import WebDriver

    playwright, browser, page = _browser_page()
    try:
        page.set_content("<html><body><h1>Product</h1><button>Add</button>"
                         "<iframe id='dialog' style='width:400px;height:200px'></iframe></body></html>")
        page.frames[1].set_content(
            "<label for='f'>Factor</label><input id='f'>"
            "<button onclick='document.body.dataset.saved = this.previousElementSibling.value'>Save conversion</button>")
        driver = WebDriver("http://x")
        driver._page = page
        observation = driver.observe()
        names = [element.name for element in observation.elements]
        assert names[0] == "Add" and "Factor" in names and "Save conversion" in names
        assert "in a dialog:" in observation.text
        factor = next(e for e in observation.elements if e.name == "Factor")
        save = next(e for e in observation.elements if e.name == "Save conversion")
        driver.act(Action("type", "factor", element=factor.id, text="1"), observation)
        driver.act(Action("click", "save", element=save.id), observation)
        frame = page.frames[1]
        assert frame.evaluate("document.body.dataset.saved") == "1"
    finally:
        browser.close()
        playwright.stop()


def test_a_file_chooser_gets_the_sites_file(tmp_path):
    """Piwigo's upload form opens the browser's file chooser; the website run must be able to upload the site's
    photo (2026-12-06: it could not, and the website run gave up)."""
    from parity.drivers.web import WebDriver

    photo = tmp_path / "seed.jpg"
    photo.write_bytes(b"\xff\xd8\xff\xe0 jpeg")
    playwright, browser, page = _browser_page()
    try:
        page.set_content("<html><body><button onclick=\"document.getElementById('f').click()\">Add photos</button>"
                         "<input type='file' id='f' style='display:none' "
                         "onchange='document.body.dataset.name = this.files[0].name'></body></html>")
        driver = WebDriver("http://x", upload_files=(photo,))
        driver._page = page
        driver._watch(page)
        observation = driver.observe()
        add = next(e for e in observation.elements if e.name == "Add photos")
        driver.act(Action("click", "add", element=add.id), observation)
        page.wait_for_function("document.body.dataset.name")
        assert page.evaluate("document.body.dataset.name") == "seed.jpg"
        assert driver.uploads == ["seed.jpg"]
        assert "file chooser: chose seed.jpg" in driver.observe().text
    finally:
        browser.close()
        playwright.stop()


def test_a_paragraph_with_a_pointer_cursor_is_listed_as_clickable():
    # Piwigo 16.3's album picker on "Upload Photos" is <p id="btnPhotosAS"> with a pointer and a jQuery handler;
    # before 2026-12-07 only div, li, tr, article, section, span and img were looked at, so it was never listed.
    from parity.drivers.web import _ATTR, _COLLECT_JS

    playwright, browser, page = _browser_page()
    try:
        page.set_content("<html><body><fieldset><div class='selectAlbumSelector'>"
                         "<p id='picker' style='cursor:pointer' onclick=\"document.title='picker opened'\">"
                         "Select or create an album</p></div></fieldset>"
                         "<p>Allowed file types: jpg, png</p></body></html>")
        data = page.evaluate(_COLLECT_JS, [_ATTR, 250, []])
        listed = [(e["role"], e["name"]) for e in data["elements"]]
        assert listed == [("clickable", "Select or create an album")]  # the plain paragraph stays text
        page.locator(f'[{_ATTR}="{data["elements"][0]["id"]}"]').click()
        assert page.title() == "picker opened"
    finally:
        browser.close()
        playwright.stop()


def test_rows_of_a_data_grid_are_listed_one_by_one():
    # qBittorrent's torrent list: <tr tabindex="-1"> rows selected by a script handler, no pointer cursor. Before
    # 2026-12-07 they were not listed, so the agent could not select the torrent whose share limit it had to set.
    from parity.drivers.web import _ATTR, _COLLECT_JS

    playwright, browser, page = _browser_page()
    try:
        page.set_content(
            "<html><body><table><tbody>"
            "<tr tabindex='-1' data-row-id='aa' onclick=\"document.title='selected aa'\"><td>Seed torrent</td><td>0 B</td></tr>"
            "<tr tabindex='-1' data-row-id='bb'><td>Other torrent</td><td>1 MB</td></tr>"
            "</tbody></table>"
            "<table><tbody><tr><td>A plain table row</td></tr></tbody></table></body></html>")
        data = page.evaluate(_COLLECT_JS, [_ATTR, 250, []])
        listed = [(e["role"], e["name"]) for e in data["elements"]]
        assert ("clickable", "Seed torrent 0 B") in listed and ("clickable", "Other torrent 1 MB") in listed
        assert not any("plain table row" in name for _role, name in listed)
        row = next(e for e in data["elements"] if e["name"].startswith("Seed torrent"))
        page.locator(f'[{_ATTR}="{row["id"]}"]').click()
        assert page.title() == "selected aa"
    finally:
        browser.close()
        playwright.stop()


def test_a_replay_signs_the_app_in_again_but_never_with_its_fixed_journey_steps():
    # MoneyBuster, 2026-12-07: the replay skipped the sign-in and found the app on the earlier run's deleted project.
    from parity.orchestrator import sign_in_kind

    assert sign_in_kind("scripted", "llm", replay=True) == "scripted"  # the site's fixed sign-in steps
    assert sign_in_kind(None, "scripted", replay=True) == "llm"  # not the replay's journey steps
    assert sign_in_kind(None, "llm", replay=False) == "llm" and sign_in_kind(None, "scripted", replay=False) == "scripted"


def test_a_blank_journey_starts_signed_out_and_signs_in_by_its_goal(tmp_path):
    # The test protocol of 2026-12-07: website, app alone and app with memory all start from nothing.
    import shutil

    from parity.config import load_config
    from parity.errors import ConfigError

    target = tmp_path / "site"
    shutil.copytree(ROOT / "tests" / "data" / "config" / "qbitcontroller-119", target)
    text = (target / "journeys.toml").read_bytes().decode("utf-8").replace("\r\n", "\n")
    marker = "blank = true\n"
    assert marker in text  # qbitcontroller-119's journey is blank since 2026-12-07
    journey = next(j for j in load_config(target).journeys if j.id == "set-ratio-limit")
    assert journey.blank is True and journey.fresh_login is False
    (target / "journeys.toml").write_bytes(text.replace(marker, marker + "fresh_login = true\n").encode("utf-8"))
    with pytest.raises(ConfigError, match="a blank journey signs in as part of its goal"):
        load_config(target)


def test_a_blank_website_run_gets_no_saved_sign_in(tmp_path, monkeypatch):
    from parity import orchestrator
    from types import SimpleNamespace

    seen = {}

    class FakeWeb:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(orchestrator, "WebDriver", FakeWeb)
    app = orchestrator.App.__new__(orchestrator.App)
    app.config = SimpleNamespace(directory=tmp_path)
    app.service = SimpleNamespace(server=SimpleNamespace(url="http://127.0.0.1:9213"),
                                  web=SimpleNamespace(headless=True, alert_selectors=(), viewport=(420, 900)),
                                  android=SimpleNamespace(timezone="", files=()))
    app.web_state = tmp_path / "web-state.json"
    app.show_browser = False
    app.make_driver("web", "/", signed_out=True)
    assert seen["storage_state"] is None
    app.make_driver("web", "/")
    assert seen["storage_state"] == app.web_state


def test_a_scripted_link_without_href_is_listed_when_it_shows_a_pointer():
    # qBittorrent 4.6's menu bar: <a id="downloadLink"> without href, a pointer cursor and a script handler.
    from parity.drivers.web import _ATTR, _COLLECT_JS

    playwright, browser, page = _browser_page()
    try:
        page.set_content("<html><body><ul><li><a id='downloadLink' style='cursor:pointer' "
                         "onclick=\"document.title='add link'\"><img alt='Add Torrent Link...'>Add Torrent Link...</a>"
                         "</li></ul><a name='anchor-only'>Plain anchor</a></body></html>")
        data = page.evaluate(_COLLECT_JS, [_ATTR, 250, []])
        listed = [(e["role"], e["name"]) for e in data["elements"]]
        assert ("link", "Add Torrent Link...") in listed
        assert not any(name == "Plain anchor" for _role, name in listed)  # no href, no pointer: not a control
        link = next(e for e in data["elements"] if e["name"] == "Add Torrent Link...")
        page.locator(f'[{_ATTR}="{link["id"]}"]').click()
        assert page.title() == "add link"
    finally:
        browser.close()
        playwright.stop()
