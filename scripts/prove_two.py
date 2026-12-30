"""Proof of a crash bug by fixed taps, without a language model: three fresh tries.

Proven only when, in all three: the app dies with the exception the report is about (its frame is asked for, not just any
crash), and the same task done in a real browser on the website is stored. The starting state is the dataset's own [[prepare]].
"""
import json, pathlib, re, shlex, subprocess, sys, time, tomllib, urllib.request
from datetime import date, timedelta
from playwright.sync_api import sync_playwright

BUG = sys.argv[1]
OUT = pathlib.Path("results/proof") / BUG
OUT.mkdir(parents=True, exist_ok=True)
cfg = tomllib.loads(pathlib.Path(f"config/{BUG}/service.toml").read_text(encoding="utf-8"))
PKG, WEB, API = cfg["android"]["package"], cfg["server"]["web_url"], cfg["server"]["api_url"]


def sh(*a, timeout=120):
    try:
        p = subprocess.run(a, capture_output=True, text=True, timeout=timeout, errors="replace")
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def adb(*a, timeout=120):
    return sh("adb", *a, timeout=timeout)[1]


code, log = sh("bash", "servers.sh", "up", BUG, timeout=1200)
print("server", code, log[-600:] if code else "up", flush=True)
if code:
    for name in sh("docker", "ps", "-a", "--format", "{{.Names}}")[1].split():
        print("-----", name, sh("docker", "logs", "--tail", "25", name)[1][-2500:], flush=True)
    sys.exit(2)
env = dict(line.split("=", 1) for line in pathlib.Path(".parity/servers.env").read_text().splitlines() if "=" in line)
KEY = "PARITY_" + BUG.upper().replace("-", "_")
SECRET = {"username": "tester", "password": env[KEY + "_PASSWORD"].strip().strip('"'), "token": env[KEY + "_TOKEN"].strip().strip('"')}


def api(method, path, body=None, ok=(200, 201, 202, 204, 404)):
    headers = {cfg["api"]["auth_header"]: cfg["api"]["auth_value"].format(token=SECRET["token"]), "Accept": "application/json"}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(API + path, data=data, method=method, headers=headers), timeout=60) as r:
            status, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode(errors="replace")
    print("  api", method, path, status, "" if status < 300 else text[:200], flush=True)
    return json.loads(text) if text.strip()[:1] in ("[", "{") else None


def pick(answer, selector):
    for part in re.findall(r"\[([^=]+)=([^\]]*)\]|([^.\[\]]+)", selector):
        answer = next(x for x in answer if str(x.get(part[0])) == part[1]) if part[0] else answer[part[2]]
    return str(answer)


def prepare(tag):
    names = {"run_tag": tag}
    for k, v in cfg.get("variables", {}).items():
        names[k] = v.format(**names)
    fill = lambda v: v.format(**names) if isinstance(v, str) else v
    for call in cfg.get("prepare", []):
        answer = api(call["method"], fill(call["path"]), {k: fill(v) for k, v in call["body"].items()} if "body" in call else None)
        for k, selector in call.get("save", {}).items():
            names[k] = pick(answer, fill(selector))
    return names


def install(url):
    apk = pathlib.Path("/tmp") / url.rsplit("/", 1)[1]
    if not apk.exists():
        urllib.request.urlretrieve(url, apk)
    adb("uninstall", PKG)
    for _ in range(4):
        adb("wait-for-device")
        code, log = sh("adb", "install", "-r", "-g", str(apk), timeout=300)
        if not code:
            return
        time.sleep(10)
    sys.exit("install failed: " + log[-300:])


def screen(name):
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml", timeout=60)
    xml = adb("exec-out", "cat", "/sdcard/ui.xml", timeout=60)
    (OUT / f"{name}.xml").write_text(xml.replace(SECRET["token"], "TOKEN").replace(SECRET["password"], "PASSWORD"), encoding="utf-8")
    found = []
    for node in re.findall(r"<node[^>]*>", xml):
        get = lambda k: (re.search(rf' {k}="([^"]*)"', node) or ["", ""])[1]
        b = list(map(int, re.findall(r"\d+", get("bounds"))))
        if len(b) == 4:
            found.append((get("text"), get("content-desc"), (b[0] + b[2]) // 2, (b[1] + b[3]) // 2, get("class")))
    return found


class Phone:
    def __init__(self, run):
        self.run, self.n, self.hits = run, 0, []

    def look(self):
        self.n += 1
        return screen(f"{self.run}-{self.n:02d}")

    def place(self, *words, top=False, tries=4, part=False):
        for _ in range(tries):
            nodes = self.look()
            for w in words:
                hit = [n for n in nodes if w.lower() in (n[0].lower(), n[1].lower()) or part and w.lower() in (n[0] + " " + n[1]).lower()]
                if hit:
                    return min(hit, key=lambda n: n[3]) if top else hit[0]
            if crash_text():
                return None
            time.sleep(3)
        return None

    def tap(self, *words, long=False, must=True, **how):
        n = self.place(*words, **how)
        self.hits.append(f"{'long ' if long else ''}{words[0]}: {'ok' if n else 'not found'}")
        if n:
            x, y = str(n[2]), str(n[3])
            adb("shell", "input", *(("swipe", x, y, x, y, "1000") if long else ("tap", x, y)))
            time.sleep(3)
        elif must:
            print("   ", self.run, words, "not on the screen:", [(t[0] or t[1]).replace(SECRET["token"], "TOKEN") for t in self.look() if t[0] or t[1]][:30], flush=True)
        return bool(n)

    def text(self, value):
        for i in range(0, len(value), 20):
            adb("shell", "input text " + shlex.quote(value[i:i + 20].replace(" ", "%s")))
            time.sleep(0.6)
        time.sleep(2)


def crash_text():
    text = adb("logcat", "-b", "crash", "-d", "-v", "brief")
    return text if "FATAL EXCEPTION" in text and PKG in text else ""


def connect(names):
    """DAVx5 with the test account, by the tool's own setup of the phone, as before every run of the tool."""
    dav = cfg["android"].get("caldav")
    if not dav:
        return
    sys.path.insert(0, "src")
    from types import SimpleNamespace as NS
    from parity.drivers.android import Adb
    from parity.drivers.android_setup import PhoneSetup
    apk = pathlib.Path("/tmp/davx5.apk")
    if not apk.exists():
        urllib.request.urlretrieve(dav["apk_url"], apk)
    wanted = NS(url=dav["url"], apk=str(apk), apk_url="", version_code=dav["version_code"])
    PhoneSetup(Adb(serial="", adb_path="adb"), NS(timezone="", caldav=wanted, nextcloud=None, package=PKG, adb="adb"), print,
               calendar=dav.get("calendar", "").format(**names), task_lists=tuple(dav.get("task_lists", ())),
               username="tester", password=SECRET["password"]).start()


def fresh(run, names):
    adb("shell", "pm", "clear", PKG)
    connect(names)
    for p in cfg["android"].get("grant", []):
        adb("shell", "pm", "grant", PKG, p)
    if "android.permission.SCHEDULE_EXACT_ALARM" in cfg["android"].get("grant", []):
        adb("shell", "cmd", "appops", "set", PKG, "SCHEDULE_EXACT_ALARM", "allow")
    adb("logcat", "-b", "crash", "-c")
    adb("shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(10)
    return Phone(run)


def grocy_app(p, names):
    p.tap("Get started"); p.tap("Own server"); p.tap("Don’t allow", "Don't allow", must=False, tries=1)
    p.tap("Enter data manually"); p.tap("HTTP", must=False)
    p.tap("http://", part=True); p.text(cfg["android"]["host"])
    p.tap("Valid API key", "API key"); p.text(SECRET["token"])
    adb("shell", "input", "keyevent", "KEYCODE_BACK"); time.sleep(2)
    p.tap("Login"); time.sleep(10)
    p.tap("Consume")
    p.tap("Consume", long=True, top=True)  # quick mode, which the report's crash log comes from
    p.tap("Product", top=True); p.text(f"Oats {names['run_tag']}")
    if not crash_text():
        adb("shell", "input", "keyevent", "KEYCODE_ENTER"); time.sleep(6)
        p.look()


def grocy_web(page, names):
    page.goto(WEB + "/login"); page.fill("#username", "tester"); page.fill("#password", SECRET["password"])
    page.keyboard.press("Enter"); page.wait_for_load_state("networkidle")
    page.goto(WEB + "/stockoverview"); page.wait_for_load_state("networkidle")
    page.screenshot(path=str(OUT / f"web-{names['run_tag']}-before.png"))
    # Every place of the website that offers to consume, in the order a person meets them; the stored amount decides.
    try:
        page.locator(f".product-consume-button[data-product-id='{names['oats_id']}']").first.click(timeout=5000)
    except Exception:  # noqa: BLE001
        print("  website: the stock overview does not offer the product", flush=True)
        page.goto(f"{WEB}/consume?embedded&product={names['oats_id']}"); page.wait_for_timeout(5000)
        print("  website: consume form, locations offered:", page.locator("#location_id option").all_inner_texts(), flush=True)
        page.screenshot(path=str(OUT / f"web-{names['run_tag']}-consume-form.png"))
        page.goto(f"{WEB}/stockentries?embedded&product={names['oats_id']}"); page.wait_for_timeout(5000)
        page.screenshot(path=str(OUT / f"web-{names['run_tag']}-entries.png"))
        page.locator(".stock-consume-button").first.click(timeout=8000)
    page.wait_for_timeout(4000)
    page.screenshot(path=str(OUT / f"web-{names['run_tag']}-after.png"))


def grocy_amount(names):
    return [float(r["amount"]) for r in api("GET", "/api/stock") if r["product"]["name"] == f"Oats {names['run_tag']}"]


def fossify_app(p, names):
    p.tap("New event")
    p.tap("Event", must=False, tries=2)
    time.sleep(4)
    p.look()


def fossify_web(page, names):
    page.goto(WEB + "/index.php/login"); page.fill("#user", "tester"); page.fill("#password", SECRET["password"])
    page.keyboard.press("Enter"); page.wait_for_timeout(8000)
    start = int(time.mktime((date.today() + timedelta(days=1)).timetuple())) + 10 * 3600
    page.goto(f"{WEB}/index.php/apps/calendar/"); page.wait_for_timeout(8000)
    welcome = page.locator("[role=dialog] button[aria-label=Close], .modal-container__close, .first-run-wizard__close-button")
    for _ in range(3):  # Nextcloud's welcome window lies over the page at the first visit
        if not welcome.count():
            break
        welcome.first.click(timeout=5000); page.wait_for_timeout(1500)
    # The website's own "New event" form, opened for tomorrow at ten; title and calendar are entered in it.
    page.goto(f"{WEB}/index.php/apps/calendar/timeGridWeek/now/new/full/0/{start}/{start + 3600}"); page.wait_for_timeout(8000)
    title = page.locator("input[placeholder='Event title'], input[placeholder='Title']").first
    if not title.count():
        page.goto(f"{WEB}/index.php/apps/calendar/"); page.wait_for_timeout(6000)
        page.locator("button").filter(has_text="Event").first.click(timeout=10000); page.wait_for_timeout(3000)
    page.screenshot(path=str(OUT / f"web-{names['run_tag']}-form.png"))
    title.fill(f"Dentist {names['run_tag']}")
    # The form's own calendar button comes after the list at the left, which names the same calendars.
    (OUT / f"web-{names['run_tag']}-form.html").write_text(page.content(), encoding="utf-8")
    page.locator("button").filter(has_text="Personal").last.click(timeout=8000); page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / f"web-{names['run_tag']}-calendars.png"))
    (OUT / f"web-{names['run_tag']}-calendars.html").write_text(page.content(), encoding="utf-8")
    page.get_by_text(names["calendar"], exact=True).last.click(timeout=8000); page.wait_for_timeout(1500)
    page.get_by_role("button", name="Save", exact=True).first.click(timeout=15000)
    page.wait_for_timeout(5000)
    page.screenshot(path=str(OUT / f"web-{names['run_tag']}-after.png"))


def fossify_events(names):
    return [e["summary"] for e in api("GET", f"/events?calendar={names['calendar']}") or []]


def shiori_app(p, names):
    """The three fields of the sign-in in their order; each text is read back, as a first letter can be lost."""
    for n, value in enumerate(("http://10.0.2.2:12133", "tester", SECRET["password"])):
        for _ in range(3):
            fields = [f for f in p.look() if "EditText" in f[4]]
            if len(fields) <= n:
                time.sleep(3); continue
            adb("shell", "input", "tap", str(fields[n][2]), str(fields[n][3])); time.sleep(1.5)
            p.text(value)
            got = [f for f in p.look() if "EditText" in f[4]][n][0]
            if len(got) == len(value):
                break
            adb("shell", "input", "keyevent", "KEYCODE_MOVE_END", *["KEYCODE_DEL"] * (len(got) + 3)); time.sleep(1)
        p.hits.append(f"field {n}: {'whole' if len(got) == len(value) else 'not whole'}")
        if "mInputShown=true" in adb("shell", "dumpsys", "input_method"):
            adb("shell", "input", "keyevent", "KEYCODE_BACK"); time.sleep(1.5)
    buttons = [f for f in p.look() if "Login" in (f[0], f[1])]
    adb("shell", "input", "tap", str(buttons[-1][2]), str(buttons[-1][3])); time.sleep(8)
    p.tap("Tides of the harbour", part=True); time.sleep(5); p.look()


def shiori_web(page, names):
    page.goto(WEB + "/"); page.wait_for_timeout(4000)  # the page has no address of its own for the sign-in
    page.locator("input[name=username]").fill("tester"); page.locator("input[name=password]").fill(SECRET["password"])
    page.keyboard.press("Enter"); page.wait_for_timeout(5000)
    page.screenshot(path=str(OUT / f"web-{names['run_tag']}-list.png"))
    with page.context.expect_page() as opened:
        page.locator("a.bookmark-link").filter(has_text="Tides of the harbour").first.click(timeout=10000)
    opened.value.wait_for_timeout(3000)
    opened.value.screenshot(path=str(OUT / f"web-{names['run_tag']}-article.png"))
    if "At spring tide the old quay stands dry" in opened.value.inner_text("body"):
        names["read"] = ["Tides of the harbour"]


def scroll_to(p, *words, times=8, **how):
    for _ in range(times):
        if p.place(*words, tries=1, **how):
            return True
        adb("shell", "input", "swipe", "540", "1500", "540", "700", "500"); time.sleep(2)
    return False


def jtx_app(p, names):
    p.tap("Tasks"); p.tap("Add Task", "Add task")
    p.tap("Collection Local", "Local", must=False, tries=2); p.tap("parity1973", part=True, must=False, tries=2)
    p.tap("Summary"); p.text(f"Lunch {names['run_tag']}")
    adb("shell", "input", "keyevent", "KEYCODE_BACK"); time.sleep(2)
    scroll_to(p, "Show all options"); p.tap("Show all options")
    scroll_to(p, "Location"); p.tap("Location")
    for letter in "Joe's cafe":  # one by one, as a person types: the app looks for contacts at each
        adb("shell", "input text " + shlex.quote(letter.replace(" ", "%s"))); time.sleep(0.7)
        if crash_text():
            break
    time.sleep(4); p.look()


def cloud_sign_in(page):
    page.goto(WEB + "/index.php/login"); page.fill("#user", "tester"); page.fill("#password", SECRET["password"])
    page.keyboard.press("Enter"); page.wait_for_timeout(8000)


def shot(page, names, what):
    page.screenshot(path=str(OUT / f"web-{names['run_tag']}-{what}.png"))
    (OUT / f"web-{names['run_tag']}-{what}.html").write_text(page.content(), encoding="utf-8")


def jtx_web(page, names):
    cloud_sign_in(page)
    page.goto(WEB + "/index.php/apps/tasks/collections/all"); page.wait_for_timeout(6000)
    box = page.locator("input[placeholder*='parity1973']").first
    box.fill(f"Lunch {names['run_tag']}"); box.press("Enter"); page.wait_for_timeout(3000)
    page.get_by_text(f"Lunch {names['run_tag']}").first.click(); page.wait_for_timeout(3000)
    shot(page, names, "task")
    page.get_by_text("Set a location").first.click(timeout=8000); page.wait_for_timeout(1000)
    page.keyboard.type("Joe's cafe"); page.keyboard.press("Enter"); page.wait_for_timeout(4000)
    shot(page, names, "after")


def jtx_read(names):
    return [task["location"] for task in api("GET", "/tasks") or [] if task["title"] == f"Lunch {names['run_tag']}"]


def etar_app(p, names):
    p.tap("More options"); p.tap("Search"); p.text(f"Dentist {names['run_tag']}")
    adb("shell", "input", "keyevent", "KEYCODE_ENTER"); time.sleep(4)
    hits = [n for n in p.look() if f"Dentist {names['run_tag']}" in n[0] + n[1] and "EditText" not in n[4]]
    p.hits.append(f"the event: {'ok' if hits else 'not found'}")
    if hits:
        adb("shell", "input", "tap", str(hits[-1][2]), str(hits[-1][3])); time.sleep(4)
    scroll_to(p, "Add reminder", part=True, times=4); p.tap("Add reminder", part=True)
    scroll_to(p, "Custom", part=True, times=4); p.tap("Custom", part=True)
    p.look()
    p.tap("OK", "Set", "Done", "Save"); time.sleep(5); p.look()


def etar_web(page, names):
    cloud_sign_in(page)
    import base64
    day = date.today() + timedelta(days=1)
    uid = re.sub(r"\W+", "-", f"Dentist {names['run_tag']}").lower()
    place = base64.b64encode(f"/remote.php/dav/calendars/tester/{names['calendar']}/{uid}.ics".encode()).decode()
    page.goto(f"{WEB}/index.php/apps/calendar/timeGridDay/{day}"); page.wait_for_timeout(8000)
    shot(page, names, "day")
    page.goto(f"{WEB}/index.php/apps/calendar/timeGridDay/{day}/edit/full/{place}/next"); page.wait_for_timeout(8000)
    shot(page, names, "form")
    page.locator("input[placeholder*='eminder'], .property-alarm-new input, [aria-label*='eminder'] input").first.click(timeout=8000)
    page.wait_for_timeout(1500); shot(page, names, "choices")
    page.locator("[role=option]").filter(has_text="before").first.click(timeout=8000); page.wait_for_timeout(1500)
    page.get_by_role("button", name=re.compile("^(Save|Update)$")).first.click(timeout=8000); page.wait_for_timeout(5000)
    shot(page, names, "after")


def etar_read(names):
    return ["a reminder" if event["reminders"] else "none" for event in api("GET", f"/events?calendar={names['calendar']}") or []]


def zone_app(p, names):
    p.tap("Settings")
    scroll_to(p, "CalDAV sync", times=14); p.tap("CalDAV sync"); p.tap("Allow", must=False, tries=1)
    p.tap(names["calendar"]); p.tap("OK"); time.sleep(3)
    scroll_to(p, "Allow changing event time zones", times=14); p.tap("Allow changing event time zones")
    adb("shell", "input", "keyevent", "KEYCODE_BACK"); time.sleep(4)
    p.tap("Search"); p.text(f"Lunch {names['run_tag']}")
    hits = [n for n in p.look() if f"Lunch {names['run_tag']}" in n[0] + n[1] and "EditText" not in n[4]]
    p.hits.append(f"the event: {'ok' if hits else 'not found'}")
    if hits:
        adb("shell", "input", "tap", str(hits[-1][2]), str(hits[-1][3])); time.sleep(5)
    if "mInputShown=true" in adb("shell", "dumpsys", "input_method"):
        adb("shell", "input", "keyevent", "KEYCODE_BACK"); time.sleep(2)
    scroll_to(p, "GMT", "UTC", part=True, times=5); p.tap("GMT", "UTC", part=True)
    time.sleep(5); p.look()


def zone_web(page, names):
    cloud_sign_in(page)
    import base64
    day = date.today() + timedelta(days=1)
    uid = re.sub(r"\W+", "-", f"Lunch {names['run_tag']}").lower()
    place = base64.b64encode(f"/remote.php/dav/calendars/tester/{names['calendar']}/{uid}.ics".encode()).decode()
    page.goto(f"{WEB}/index.php/apps/calendar/timeGridDay/{day}/edit/full/{place}/next"); page.wait_for_timeout(9000)
    shot(page, names, "form")
    zone = re.compile("time ?zone", re.I)
    opener = page.get_by_role("button", name=zone)
    if not opener.count():
        opener = page.locator("[class*='timezone'], [class*='time-zone']")
    opener.first.click(timeout=8000); page.wait_for_timeout(2000); shot(page, names, "zone")
    box = page.locator("[class*='timezone'] input, .v-popper__popper--shown input, input[aria-label*='ime zone'], input[placeholder*='ime zone']").last
    box.click(timeout=8000); page.keyboard.type("London", delay=60); page.wait_for_timeout(2000); shot(page, names, "choices")
    page.locator("[role=option]").filter(has_text="London").first.click(timeout=8000); page.wait_for_timeout(1500)
    page.keyboard.press("Escape") if page.locator(".v-popper__popper--shown").count() else None
    page.wait_for_timeout(1000); shot(page, names, "chosen")
    page.get_by_role("button", name=re.compile("^(Save|Update)$")).first.click(timeout=8000); page.wait_for_timeout(5000)
    shot(page, names, "after")


def zone_read(names):
    return [event["time_zone"] for event in api("GET", f"/events?calendar={names['calendar']}") or []]


KIND = {"fossify-34": (zone_app, zone_web, zone_read, ["UTC"], ["Europe/London"],
                       ("BadParcelableException", "org.fossify.calendar.models.Event", "NotSerializableException: org.fossify.calendar.models.Attendee")),
        "jtx-1973": (jtx_app, jtx_web, jtx_read, [], ["Joe's cafe"], ("Unterminated quote in 'data1 LIKE", "getLocalAddresses")),
        "etar-2273": (etar_app, etar_web, etar_read, ["none"], ["a reminder"], ("AdapterView.getTag()", "EventInfoFragment.java:607", "showCustomReminderDialog")),
        "shiori-48": (shiori_app, shiori_web, lambda names: names.get("read", []), [], ["Tides of the harbour"],
                      ("IllegalArgumentException: Navigation destination that matches request", "readable_content")),
        "grocy-959": (grocy_app, grocy_web, grocy_amount, [3.0], [2.0],
                      ("NullPointerException", "StockLocation.getLocationName()", "FormDataConsume.getConfirmationText")),
        "fossify-1030": (fossify_app, fossify_web, fossify_events, [], None, ("NoSuchElementException: List is empty",))}[BUG]
do_app, do_web, read, start, target, marks = KIND

def boot():
    """The phone, started after adb has made its key: one started at the same time refused every command ("unauthorized")."""
    sh("adb", "start-server")
    for turn in range(3):
        phone = subprocess.Popen(["emulator", "-avd", "parity", "-no-window", "-no-audio", "-no-boot-anim", "-gpu", "swiftshader_indirect"],
                                 stdout=open(OUT / f"emulator-{turn}.log", "w"), stderr=subprocess.STDOUT)
        end = time.monotonic() + 240
        while time.monotonic() < end:
            if adb("shell", "getprop", "sys.boot_completed", timeout=15).strip() == "1":
                return
            time.sleep(3)
        print("the phone did not start:", adb("devices")[-200:], flush=True)
        phone.kill(); sh("adb", "kill-server"); time.sleep(5); sh("adb", "start-server")
    sys.exit("no phone")


boot()
time.sleep(20)
install(cfg["android"]["apk_url"])
rows = []
for n in (1, 2, 3):
    names = prepare(f"p{n}{int(time.time()) % 10000}")
    row = {"try": n, "start": read(names)}
    phone = fresh(f"try{n}", names)
    do_app(phone, names)
    trace = crash_text()
    (OUT / f"try{n}-crash.txt").write_text(trace, encoding="utf-8")
    row |= {"crash": bool(trace), "the_reports_crash": bool(trace) and all(m in trace for m in marks), "taps": phone.hits, "after_app": read(names)}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        try:
            do_web(page, names)
        except Exception as e:  # noqa: BLE001 - reported, and the stored data decides
            row["website_error"] = str(e)[:300]
            page.screenshot(path=str(OUT / f"web-{names['run_tag']}-error.png"))
        browser.close()
    row["after_website"] = read(names)
    row["website_right"] = row["after_website"] == (target if target is not None else [f"Dentist {names['run_tag']}"])
    row["start_right"] = row["start"] == start and row["after_app"] == start
    print(json.dumps(row), flush=True)
    rows.append(row)
    for call in cfg.get("cleanup", []):  # as the tool does after each run: old calendars push the next one off DAVx5's screen
        api(call["method"], call["path"].format(**names))
result = {"bug": BUG, "tries": rows, "proven": all(r["the_reports_crash"] and r["website_right"] and r["start_right"] for r in rows)}
if cfg["android"].get("apk_fixed_url"):
    install(cfg["android"]["apk_fixed_url"])
    names = prepare(f"f{int(time.time()) % 10000}")
    phone = fresh("fixed", names)
    do_app(phone, names)
    texts = [t[0] or t[1] for t in phone.look() if t[0] or t[1]]
    result["fixed_version"] = {"crash": bool(crash_text()), "taps": phone.hits, "screen": texts[:20]}
(OUT / "proof.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
print("RESULT", BUG, "PROVEN" if result["proven"] else "NOT PROVEN", json.dumps(result.get("fixed_version")), flush=True)
sys.exit(0 if result["proven"] else 1)
