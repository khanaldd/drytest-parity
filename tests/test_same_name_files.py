"""Two test files with one name, each in a folder of its own (Nextcloud Talk #2280: a shared picture replaces an earlier one)."""
import pytest

from parity.models import Action


def test_the_website_gets_files_of_one_name_one_after_the_other(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    from parity.drivers.web import WebDriver
    files = []
    for day in ("Monday", "Tuesday"):
        (tmp_path / day).mkdir()
        files.append(tmp_path / day / "timetable.png")
        files[-1].write_text(day)
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(str(exc))
        page = browser.new_page()
        page.set_content("<button onclick=\"document.getElementById('f').click()\">Attach</button><input type='file' multiple id='f' "
                         "style='display:none' onchange='(async () => { document.body.dataset.sent = (document.body.dataset.sent || \"\")"
                         " + this.files.length + await this.files[0].text() + \" \"; this.value = \"\"; })()'>")
        driver = WebDriver("http://x", upload_files=tuple(files))
        driver._page = page
        driver._watch(page)
        for sent in ("1Monday ", "1Monday 1Tuesday "):
            seen = driver.observe()
            driver.act(Action("click", "attach", element=next(e.id for e in seen.elements if e.name == "Attach")), seen)
            page.wait_for_function("(sent) => document.body.dataset.sent === sent", arg=sent, timeout=5000)
        assert driver.uploads == ["Monday/timetable.png", "Tuesday/timetable.png"]
        assert "file chooser: chose Tuesday/timetable.png" in driver.observe().text
        browser.close()


def test_the_phone_keeps_the_folder_of_a_file(tmp_path):
    from parity.drivers.android import AndroidDriver

    class Phone:
        calls: list[str] = []

        def shell(self, command, **_):
            self.calls.append(command)
            return ""

        def run(self, *command, **_):
            self.calls.append(" ".join(command))
            return "1 file pushed"

    driver = AndroidDriver.__new__(AndroidDriver)
    driver._adb = Phone()
    for name in ("files/Monday/timetable.png", "files/note.txt"):
        driver.push_file(tmp_path / name)
    pushed = [call.rsplit(" ", 1)[1] for call in Phone.calls if call.startswith("push ")]
    assert pushed == ["/sdcard/Download/Monday/timetable.png", "/sdcard/Download/note.txt"]
    assert [call for call in Phone.calls if call.startswith("mkdir")] and "Monday" in Phone.calls[0]


def test_files_of_earlier_reports_leave_the_phone_before_this_ones_come(tmp_path):
    from test_android import FakeAdb, driver_with
    photo = tmp_path / "files" / "harbour.jpg"
    photo.parent.mkdir()
    photo.write_bytes(b"x")
    fake = FakeAdb(replies={"snapshot load": "OK", "getprop sys.boot_completed": "1"})
    driver_with(fake, reset="none", files=(photo,), old_files=("Library.xml", "Monday", "harbour.jpg")).open()
    flat = [" ".join(call) for call in fake.calls]
    cleared = next(i for i, call in enumerate(flat) if "rm -rf" in call)
    assert all(f"/sdcard/Download/{name}" in flat[cleared] for name in ("Library.xml", "Monday", "harbour.jpg"))
    assert cleared < flat.index(f"push {photo} /sdcard/Download/harbour.jpg")
    # A report without files leaves the folder alone.
    fake = FakeAdb(replies={"snapshot load": "OK", "getprop sys.boot_completed": "1"})
    driver_with(fake, reset="none", old_files=("Library.xml",)).open()
    assert not any("rm -rf" in " ".join(call) for call in fake.calls)
