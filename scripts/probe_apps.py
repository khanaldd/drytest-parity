"""First look at a crash report by fixed taps, without a language model: does the reported version die at the reported step?

Two fresh tries of the app side only, on the server of a bug of the same app. Every screen is kept. A crash found here is not a
proof yet: that needs the bug's own setup, three tries, the fixed version and the website's part."""
import base64, json, os, pathlib, re, shlex, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

CASE = sys.argv[1]
OUT = pathlib.Path("results/proof") / CASE
OUT.mkdir(parents=True, exist_ok=True)
GH = "https://github.com"
CASES = {
    "fossify-34": dict(pkg="org.fossify.calendar", apk=f"{GH}/FossifyOrg/Calendar/releases/download/1.6.1/calendar-11-foss-release.apk", server="fossify-641"),
    "grocy-831": dict(pkg="xyz.zedler.patrick.grocy", apk=f"{GH}/patzly/grocy-android/releases/download/v3.5.1/Grocy-Android-v3.5.1.apk", server="grocy-778"),
    "jtx-1973": dict(pkg="at.techbee.jtx", apk=f"{GH}/TechbeeAT/jtxBoard/releases/download/v2.12.0/jtxBoard-v2.12.0.apk"),
    "etar-2273": dict(pkg="ws.xsoh.etar", apk="https://f-droid.org/repo/ws.xsoh.etar_58.apk", server="etar-2197"),
    "readyou-1059": dict(pkg="me.ash.reader", apk=f"{GH}/ReadYouApp/ReadYou/releases/download/0.13.1/ReadYou-0.13.1-15b8ba2.apk", server="readyou-398"),
    "shiori-48": dict(pkg="com.desarrollodroide.pagekeeper", apk=f"{GH}/DesarrolloAntonio/Shiori-Android-Client/releases/download/v1.35/Shiori.v1.35.apk", server="shiori-49"),
    "nextcloud-talk-5956": dict(pkg="com.nextcloud.talk2", apk=f"{GH}/nextcloud/talk-android/releases/download/v23.0.0/nextcloud-talk-23.0.0.apk", server="nextcloud-talk-5420"),
}
case = CASES[CASE]
PKG = case["pkg"]


def sh(*a, timeout=120, stdin=None):
    try:
        p = subprocess.run(a, capture_output=True, text=True, timeout=timeout, errors="replace", input=stdin)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def adb(*a, timeout=120):
    return sh("adb", *a, timeout=timeout)[1]


def key(name, wait=2):
    adb("shell", "input", "keyevent", name); time.sleep(wait)


PASSWORD = TOKEN = ""
if case.get("server"):
    code, log = sh("bash", "servers.sh", "up", case["server"], timeout=1200)
    print("server", code, log[-600:] if code else "up", flush=True)
    if code:
        sys.exit(2)
    env = dict(line.split("=", 1) for line in pathlib.Path(".parity/servers.env").read_text().splitlines() if "=" in line)
    k = "PARITY_" + case["server"].upper().replace("-", "_")
    PASSWORD, TOKEN = (env.get(k + e, "").strip().strip('"') for e in ("_PASSWORD", "_TOKEN"))


def hide(text):
    for secret in (PASSWORD, TOKEN):
        text = text.replace(secret, "SECRET") if len(secret) > 5 else text
    return text


def http(method, url, body=None, headers=None, kind="application/json"):
    data = body.encode() if isinstance(body, str) else json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Accept": "application/json", **({"Content-Type": kind} if data else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, text = r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode(errors="replace")
    print("  http", method, url.split("/", 3)[-1][:80], status, "" if status < 300 else hide(text[:200]), flush=True)
    return json.loads(text) if text.strip()[:1] in ("[", "{") else text


BASIC = {"Authorization": "Basic " + base64.b64encode(f"tester:{PASSWORD}".encode()).decode(), "OCS-APIRequest": "true"}


def fetch(url, to):
    to = pathlib.Path(to)
    if not to.exists():
        to.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, to)
    return to


def crash_text():
    text = adb("logcat", "-b", "crash", "-d", "-v", "brief")
    return text if "FATAL EXCEPTION" in text and PKG in text else ""


class Phone:
    def __init__(self, run):
        self.run, self.n, self.trail = run, 0, []

    def look(self):
        self.n += 1
        adb("shell", "uiautomator", "dump", "/sdcard/ui.xml", timeout=60)
        xml = hide(adb("exec-out", "cat", "/sdcard/ui.xml", timeout=60))
        (OUT / f"{self.run}-{self.n:02d}.xml").write_text(xml, encoding="utf-8")
        found = []
        for node in re.findall(r"<node[^>]*>", xml):
            get = lambda k: (re.search(rf' {k}="([^"]*)"', node) or ["", ""])[1].replace("&#10;", " ").replace("&apos;", "'")
            b = list(map(int, re.findall(r"\d+", get("bounds"))))
            if len(b) == 4 and b[2] > b[0] and b[3] > b[1]:
                found.append(NS(text=get("text"), desc=get("content-desc"), hint=get("hint"), x=(b[0] + b[2]) // 2, y=(b[1] + b[3]) // 2, edit="EditText" in get("class")))
        return found

    def note(self, what):
        self.trail.append(what)
        print(f"   {self.run} {what}", flush=True)

    def find(self, words, scroll=0, tries=3, part=False, last=False):
        for turn in range(tries + scroll):
            if crash_text():
                return None
            nodes = self.look()
            for w in words:
                low = w.lower()
                hit = [n for n in nodes if low in (n.text.lower(), n.desc.lower(), n.hint.lower()) or part and low in f"{n.text} {n.desc} {n.hint}".lower()]
                if hit:
                    return hit[-1 if last else 0]
            if turn >= tries - 1 and scroll:
                adb("shell", "input", "swipe", "540", "1500", "540", "700", "400")
            time.sleep(2)
        self.note(f"NOT FOUND {words}; screen: {[n.text or n.desc or n.hint for n in nodes if n.text or n.desc or n.hint][:40]}")
        return None

    def tap(self, *words, wait=3, long=False, **how):
        n = self.find(words, **how)
        if n:
            x, y = str(n.x), str(n.y)
            adb("shell", "input", *(("swipe", x, y, x, y, "1000") if long else ("tap", x, y)))
            self.note(f"tapped {words[0]}")
            time.sleep(wait)
        return bool(n)

    def field(self, i, value, enter=False):
        """The i-th text field of the screen gets this value."""
        for _ in range(4):
            fields = [n for n in self.look() if n.edit]
            if len(fields) > i:
                adb("shell", "input", "tap", str(fields[i].x), str(fields[i].y)); time.sleep(1.5)
                for _ in range(3):
                    self.text(value)
                    now = [n for n in self.look() if n.edit]
                    got = now[i].text if len(now) > i else ""
                    if got == hide(value) or not value.startswith("http") and len(got) == len(value):  # a password shows as dots; look() hides it too
                        break
                    key("KEYCODE_MOVE_END", 0.5)  # a first letter typed before the field was ready is lost
                    adb("shell", "input", "keyevent", *["KEYCODE_DEL"] * (len(got) + 3)); time.sleep(1)
                self.note(f"typed into field {i}, {'whole' if len(got) == len(value) or got == hide(value) else 'NOT WHOLE'}")
                if enter:
                    key("KEYCODE_ENTER", 4)
                return True
            time.sleep(3)
        self.note(f"NO FIELD {i}")
        return False

    def text(self, value):
        for i in range(0, len(value), 20):
            adb("shell", "input text " + shlex.quote(value[i:i + 20].replace(" ", "%s"))); time.sleep(0.5)
        time.sleep(1.5)

    def closed_keyboard(self):
        if "mInputShown=true" in adb("shell", "dumpsys", "input_method"):
            key("KEYCODE_BACK")


def grant():
    """What the install allowed and clearing the app took away again: no permission question lies over a screen."""
    asked = adb("shell", "dumpsys", "package", PKG).split("requested permissions:")[-1].split("install permissions:")[0]
    for name in sorted(set(re.findall(r"android\.permission\.[A-Z_]+", asked))):
        adb("shell", "pm", "grant", PKG, name)
    adb("shell", "cmd", "appops", "set", PKG, "SCHEDULE_EXACT_ALARM", "allow")  # Etar opens Android's page for it at every start


def launch(wait=9):
    adb("shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1"); time.sleep(wait)


# ----- the reports' steps -----

def jtx(p, n):
    p.tap("Tasks"); p.tap("Add Task", "Add task")
    p.tap("Summary"); p.text(f"Lunch {n}"); p.closed_keyboard()
    p.tap("Show all options", scroll=6)
    p.tap("OK", tries=1); p.tap("Don’t allow", "Don't allow", tries=1)
    if p.tap("Location", scroll=10):
        p.text("Joe's cafe")
    time.sleep(5); p.look()


def etar_prepare(n):
    sys.path.insert(0, "src")
    from parity.drivers.android import Adb
    from parity.drivers.android_setup import PhoneSetup
    cal, web = f"cal{n}", "http://127.0.0.1:9254"
    http("POST", "http://127.0.0.1:9257/calendars", {"name": cal}, {"Authorization": f"Basic {TOKEN}"})
    day = datetime.now().strftime("%Y%m%d")
    ics = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//parity//EN", "BEGIN:VEVENT", f"UID:dentist-{n}", f"DTSTAMP:{day}T000000Z",
                       f"DTSTART:{day}T235000Z", f"DTEND:{day}T235900Z", f"SUMMARY:Dentist {n}", "END:VEVENT", "END:VCALENDAR", ""])
    http("PUT", f"{web}/remote.php/dav/calendars/tester/{cal}/dentist-{n}.ics", ics, BASIC, "text/calendar")
    apk = fetch("https://f-droid.org/archive/at.bitfire.davdroid_405090005.apk", "/tmp/davx5.apk")
    dav = NS(url="http://10.0.2.2:9254/remote.php/dav/", apk=str(apk), apk_url="", version_code=405090005)
    PhoneSetup(Adb(serial="", adb_path="adb"), NS(timezone="", caldav=dav, nextcloud=None, package=PKG, adb="adb"), print,
               calendar=cal, username="tester", password=PASSWORD).start()


def etar(p, n):
    p.tap("More options"); p.tap("Search"); p.text(f"Dentist {n}"); key("KEYCODE_ENTER", 4)
    p.tap(f"Dentist {n}", part=True, last=True)
    p.tap("Add reminder", "Reminders", scroll=4, last=True)
    p.look()
    p.tap("Custom", "Custom…", "Custom...", part=True, scroll=3)
    p.look()
    p.tap("OK", "Set", "Done", "Save"); time.sleep(4); p.look()


def readyou(p, n):
    p.tap("Agree"); p.tap("Allow", tries=1); p.tap("Settings"); p.tap("Accounts", part=True); p.tap("Add accounts", part=True); p.tap("Fever")
    p.field(0, "http://10.0.2.2:12850/api/fever.php"); p.field(1, "tester"); p.field(2, PASSWORD); p.closed_keyboard()
    p.tap("Add", wait=15); p.look()
    adb("shell", "am", "force-stop", PKG); launch()
    p.tap("Refresh", wait=10)
    p.tap("Harbour News", part=True, last=True, wait=5)
    nodes = [x for x in p.look() if len(x.text) > 12 and x.y > 700]
    if nodes:
        adb("shell", "input", "tap", str(nodes[0].x), str(nodes[0].y)); p.note(f"opened the article {nodes[0].text[:40]!r}"); time.sleep(5); p.look()
        key("KEYCODE_BACK", 4)
    p.tap("Mark All as Read", "Mark as read", part=True)
    p.look()
    p.tap("7d", "Mark all as read", "1d", part=True); time.sleep(5); p.look()


def shiori_prepare(n):
    web = "http://127.0.0.1:12131"
    s = http("POST", web + "/api/v1/auth/login", {"username": "tester", "password": PASSWORD, "remember_me": True})["message"]["session"]
    http("POST", web + "/api/bookmarks", {"url": f"http://parity.example/{n}", "title": f"Harbour guide {n}", "excerpt": "Tides and piers", "tags": [], "createArchive": False, "public": 0}, {"X-Session-Id": s})


def shiori(p, n):
    p.field(0, "http://10.0.2.2:12131"); p.closed_keyboard(); p.field(1, "tester"); p.closed_keyboard(); p.field(2, PASSWORD); p.closed_keyboard()
    p.tap("Login", last=True, wait=8); p.look()
    p.tap(f"Harbour guide {n}", part=True, wait=6); p.look()


def talk_prepare(n):
    web = "http://127.0.0.1:16350/ocs/v2.php/apps/spreed/api"
    room = http("POST", web + "/v4/room", {"roomType": 1, "invite": "mira"}, BASIC)["ocs"]["data"]["token"]
    msg = http("POST", f"{web}/v1/chat/{room}", {"message": f"Timetable {n}"}, BASIC)["ocs"]["data"]["id"]
    # The reporter's came from another chat program with the move to Talk; the API and the website refuse a reaction that is no emoji.
    http("POST", f"{web}/v1/reaction/{room}/{msg}", {"reaction": ":thank_you:"}, BASIC)
    db = sh("docker", "ps", "--format", "{{.Names}}")[1].split()
    db = next(c for c in db if "talk-5420" in c and "db" in c)
    sql = f"""
insert into oc_comments (parent_id,topmost_parent_id,children_count,actor_type,actor_id,message,verb,creation_timestamp,object_type,object_id)
 select id,id,0,'users','tester',':thank_you:','reaction',utc_timestamp(),object_type,object_id from oc_comments where id={msg};
insert into oc_reactions (parent_id,message_id,actor_type,actor_id,reaction) values ({msg},last_insert_id(),'users','tester',':thank_you:');
update oc_comments set reactions='{{":thank_you:":1}}' where id={msg};"""
    print("  sql", sh("docker", "exec", "-i", db, "mariadb", "-unextcloud", "-pnextcloud-local-test", "nextcloud", stdin=sql), flush=True)
    seen = http("GET", f"{web}/v1/chat/{room}?lookIntoFuture=0&limit=5", None, BASIC)
    print("  reactions the server gives:", [m.get("reactions") for m in seen["ocs"]["data"]], flush=True)


def talk(p, n):
    p.field(0, "http://10.0.2.2:16350"); p.closed_keyboard(); p.look()
    if not p.tap("Test server connection", tries=2, wait=8):
        key("KEYCODE_ENTER", 8)
    # Chrome opens for the sign-in and greets its first user.
    p.tap("Stay signed out", "Use without an account", tries=2, wait=6); p.tap("No thanks", "Got it", tries=2, wait=6)
    p.look()
    p.tap("Log in", wait=8, tries=5)
    p.field(0, "tester"); p.field(1, PASSWORD, enter=True); time.sleep(8)
    p.tap("Grant access", wait=12, tries=5); p.look()
    adb("shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1"); time.sleep(12); p.look()  # back from the browser
    p.tap("Allow", tries=1)
    p.tap("Mira Holm", part=True, wait=8, tries=5); p.look()


def fossify_prepare(n):
    sys.path.insert(0, "src")
    from parity.drivers.android import Adb
    from parity.drivers.android_setup import PhoneSetup
    cal, web = f"cal{n}", "http://127.0.0.1:9255"
    http("POST", "http://127.0.0.1:9258/calendars", {"name": cal}, {"Authorization": f"Basic {TOKEN}"})
    day = (datetime.now() + timedelta(days=1)).strftime("%Y%m%d")
    ics = "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//parity//EN", "BEGIN:VEVENT", f"UID:lunch-{n}", f"DTSTAMP:{day}T000000Z",
                       f"DTSTART:{day}T170000Z", f"DTEND:{day}T180000Z", f"SUMMARY:Lunch {n}", "ORGANIZER;CN=tester:mailto:tester@example.com",
                       "ATTENDEE;CN=Alice;PARTSTAT=ACCEPTED:mailto:alice@example.com", "ATTENDEE;CN=Bob;PARTSTAT=NEEDS-ACTION:mailto:bob@example.com",
                       "END:VEVENT", "END:VCALENDAR", ""])
    http("PUT", f"{web}/remote.php/dav/calendars/tester/{cal}/lunch-{n}.ics", ics, BASIC, "text/calendar")
    apk = fetch("https://f-droid.org/archive/at.bitfire.davdroid_405090005.apk", "/tmp/davx5.apk")
    dav = NS(url="http://10.0.2.2:9255/remote.php/dav/", apk=str(apk), apk_url="", version_code=405090005)
    PhoneSetup(Adb(serial="", adb_path="adb"), NS(timezone="", caldav=dav, nextcloud=None, package=PKG, adb="adb"), print,
               calendar=cal, username="tester", password=PASSWORD).start()


def fossify(p, n):
    if not p.tap("Settings", tries=2):
        p.tap("More options"); p.tap("Settings")
    p.tap("CalDAV sync", scroll=4, wait=5); p.tap("Allow", tries=1); p.tap(f"cal{n}", part=True, scroll=2); p.tap("OK", wait=5)
    p.tap("Allow changing event time zones", part=True, scroll=9)
    key("KEYCODE_BACK", 4)
    p.tap("Search"); p.text(f"Lunch {n}"); time.sleep(3)
    p.tap(f"Lunch {n}", part=True, last=True, wait=5); p.look()
    p.closed_keyboard()
    p.tap("GMT", "New York", "UTC", part=True, scroll=4, wait=6); p.look()


def grocy(p, n):
    p.tap("Get started"); p.tap("Own server"); p.tap("Don’t allow", "Don't allow", tries=1)
    p.tap("Enter data manually"); p.tap("HTTP", tries=1)
    p.field(0, "http://10.0.2.2:9250"); p.closed_keyboard(); p.field(1, TOKEN); p.closed_keyboard()
    p.tap("Login", last=True, wait=12); p.look()
    if not p.tap("Master data", part=True, scroll=4):
        p.tap("More options", "Menu", "Open menu"); p.tap("Master data", part=True)
    p.tap("Locations", part=True, wait=5); p.look()
    p.tap("Scan", wait=5)  # the round button of the list adds a location; the app calls it "Scan"
    p.look()
    p.field(0, f"Cellar {n}"); p.look()
    p.tap("Scan", wait=8); p.look()  # saved with the keyboard open: closing it first is the workaround the report names


STEPS = {"fossify-34": (fossify_prepare, fossify), "grocy-831": (None, grocy), "jtx-1973": (None, jtx), "etar-2273": (etar_prepare, etar), "readyou-1059": (None, readyou), "shiori-48": (shiori_prepare, shiori),
         "nextcloud-talk-5956": (talk_prepare, talk)}[CASE]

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
apk = fetch(case["apk"], "/tmp/app.apk")
for _ in range(4):
    code, log = sh("adb", "install", "-r", "-g", str(apk), timeout=300)
    if not code:
        break
    time.sleep(10)
print("install", code, log[-300:], re.findall(r"version(?:Name|Code)=\S+", adb("shell", "dumpsys", "package", PKG))[:2], flush=True)
rows = []
for t in (1, 2):
    n = f"p{t}{int(time.time()) % 10000}"
    row = {"try": t}
    try:
        adb("shell", "pm", "clear", PKG)
        if STEPS[0]:
            STEPS[0](n)
        grant()
        adb("logcat", "-b", "all", "-c")
        launch()
        phone = Phone(f"try{t}")
        STEPS[1](phone, n)
        row["trail"] = phone.trail
    except Exception as e:  # noqa: BLE001 - a first look: what went wrong is part of the answer
        row["error"] = hide(f"{type(e).__name__}: {e}"[:400])
    (OUT / f"try{t}-end.png").write_bytes(subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True).stdout)
    trace = hide(crash_text())
    (OUT / f"try{t}-crash.txt").write_text(trace, encoding="utf-8")
    if not trace or PKG == "me.ash.reader":  # Read You shows a page of its own for a crash and names the cause only in the log
        (OUT / f"try{t}-log.txt").write_text(hide(adb("logcat", "-d", "-v", "brief", "*:W"))[-200000:], encoding="utf-8")
    row |= {"crash": bool(trace), "exception": re.findall(r"(?m)^E/AndroidRuntime\(\s*\d+\): ((?:Caused by: )?[\w.$]+(?:Exception|Error)[^\n]*)", trace)[:3]}
    print("ROW", json.dumps(row)[:1500], flush=True)
    rows.append(row)
(OUT / "probe.json").write_text(json.dumps({"case": CASE, "tries": rows}, indent=1), encoding="utf-8")
print("PROBE", CASE, sum(r["crash"] for r in rows), "of", len(rows), "crashed", flush=True)
