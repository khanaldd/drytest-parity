"""Looks at two screens with the tool's own drivers and fixed steps, without a language model: BeeCount's website when an account
cannot be created, and Element's message field when a member is to be mentioned."""
import json, os, pathlib, re, subprocess, sys, time

BUG = sys.argv[1]
OUT = pathlib.Path("results/proof") / BUG
OUT.mkdir(parents=True, exist_ok=True)
if subprocess.run(["bash", "servers.sh", "up", BUG]).returncode:
    sys.exit(2)
sys.path.insert(0, "src")
from parity.cli import _log, servers_env_file
from parity.config import load_config
from parity.dotenv import load_env_file
from parity.models import Action
from parity.orchestrator import App

WAY = json.loads(r'''{"lespas-105": [["click", "clickable", "https://", 0, null], ["type", "textbox", "host", 0, "10.0.2.2:12405"], ["press", null, "", 0, "Enter"], ["click", "button", "Log in", 0, null], ["click", "clickable", "webview", 0, null], ["type", "textbox", "Account name or email", 0, "tester"], ["press", null, "", 0, "Enter"], ["click", "clickable", "Back to login", 0, null], ["type", "textbox", "Password", 0, "<<password>>"], ["click", "button", "Log in", 0, null], ["click", "button", "Grant access", 0, null], ["click", "button", "SET", 0, null], ["click", "button", "Add photos", 0, null], ["click", "clickable", "Photo taken on Jan 28, 2023 12:00 PM", 0, null], ["click", "clickable", "Photo taken on Jan 28, 2023 12:00 PM", 1, null], ["click", "clickable", "Photo taken on Jan 28, 2023 12:00 PM", 0, null], ["click", "clickable", "Photo taken on Jan 28, 2023 12:00 PM", 0, null], ["click", "clickable", "Photo taken on Jan 28, 2023 12:00 PM", 0, null], ["click", "clickable", "Done", 0, null], ["click", "clickable", "Create new album", 0, null], ["type", "textbox", "name textinputedittext", 0, "Album 1fda9e82"]], "readyou-398": [["click", "clickable", "Agree", 0, null], ["click", "clickable", "Settings", 0, null], ["click", "clickable", "Accounts Local, FreshRSS", 0, null], ["click", "clickable", "Add accounts Local, Services, Self-Hosted", 0, null], ["click", "clickable", "Fever Deprecated. Not recommended.", 0, null], ["type", "textbox", "text field", 0, "http://10.0.2.2:12850/api/fever.php"], ["type", "textbox", "Username", 0, "tester"], ["type", "textbox", "Password", 0, "<<password>>"], ["click", "clickable", "Add", 0, null], ["click", "clickable", "", 0, null], ["click", "clickable", "Back", 0, null]], "paperless-mobile-120": [["type", "textbox", "Server Address", 0, "http://10.0.2.2:12908"], ["click", "button", "Test connection", 0, null], ["click", "button", "Continue", 0, null], ["type", "textbox", "Username", 0, "tester"], ["type", "textbox", "Password", 0, "<<password>>"], ["click", "button", "Sign In", 0, null], ["click", "button", "Next", 0, null], ["click", "button", "Next", 0, null], ["click", "button", "Done", 0, null], ["click", "clickable", "Scanner Tab 2 of 4", 0, null]]}''')
root = pathlib.Path.cwd()
load_env_file(servers_env_file(root))
app = App(root, load_config(root / "config" / BUG), _log)
password = app.password()


def show(name, obs):
    text = (f"location: {obs.location}\n{obs.text}\n" + "\n".join(f"[{e.id}] {e.role} {e.name!r} value={e.value!r}" for e in obs.elements))
    text = text.replace(password, "SECRET")
    (OUT / f"{name}.txt").write_text(text, encoding="utf-8")
    print(f"--- {name}\n{text[:2500]}", flush=True)


def pick(obs, words, role=None, last=False):
    hits = [e for e in obs.elements if re.search(words, e.name, re.I) and (role is None or e.role == role)]
    if not hits:
        raise SystemExit(f"NOT FOUND {words}: {[e.name for e in obs.elements]}")
    return hits[-1 if last else 0].id


def do(driver, kind, words, text=None, role=None, last=False, wait=2.0):
    for turn in range(8):
        obs = driver.observe()
        if any(re.search(words, e.name, re.I) and (role is None or e.role == role) for e in obs.elements):
            break
        time.sleep(2)
    driver.act(Action(kind, words, element=pick(obs, words, role, last), text=text), obs)
    print("did", kind, words, flush=True)
    time.sleep(wait)


if BUG == "beecount-574":
    d = app.make_driver("web", "/", signed_out=True)
    d.open()
    do(d, "type", "email", "tester@example.test", "textbox", wait=0)
    do(d, "type", "password", password, "textbox", wait=0)
    do(d, "click", "^log ?in$|^sign in$", role="button", wait=4)
    do(d, "click", "^accounts$")
    do(d, "click", "create account")
    do(d, "type", "^name", "Real estate x1", "textbox", wait=0)
    do(d, "type", "^init", "100", "textbox", wait=0)
    do(d, "click", "^create account$", role="button", last=True, wait=0)
    for i in range(6):
        show(f"after-{i}", d.observe())
        found = d._page.evaluate("""() => [...document.querySelectorAll('body *')].filter(e => !e.children.length && /ledger from/i.test(e.innerText || ''))
          .map(e => { const up = []; for (let a = e; a && a !== document.documentElement; a = a.parentElement) { const c = getComputedStyle(a), r = a.getBoundingClientRect();
            up.push({tag: a.tagName, attrs: [...a.attributes].map(x => x.name + '=' + x.value.slice(0, 160)).join(' '), position: c.position, z: c.zIndex, events: c.pointerEvents, box: [r.x, r.y, r.width, r.height].map(Math.round)}); } return up; })""")
        print(i, "TOAST", json.dumps(found), flush=True)
        d._page.screenshot(path=str(OUT / f"after-{i}.png"))
        time.sleep(1)
    d.close()
elif BUG == "kitchenowl-759":
    for turn in range(3):
        d = app.make_driver("web", "/", signed_out=True)
        d.open(); time.sleep(5)
        obs = d.observe()
        if any("accessibility" in e.name.lower() for e in obs.elements):
            do(d, "click", "accessibility")
        do(d, "type", "^Username$", "tester", "textbox", last=bool(turn % 2), wait=1)
        do(d, "type", "^Password$", password, "textbox", wait=1)
        do(d, "click", "^login$", role="button", wait=6)
        obs = d.observe(); show(f"{turn}-signed-in", obs)
        print("RESULT", turn, "signed in:", "/signin" not in obs.location and "Wrong" not in obs.text, flush=True)
        d.close()
elif BUG == "fossify-641":
    d = app.make_driver("web", "/", signed_out=True)
    d.open()
    do(d, "type", "account name", "tester", "textbox", wait=0)
    do(d, "type", "^password", password, "textbox", wait=0)
    do(d, "click", "^log in$", role="button", wait=6)
    do(d, "click", "^calendar$", role="link", wait=8)
    obs = d.observe(); show("calendar", obs); d._page.screenshot(path=str(OUT / "calendar.png"))
    print("RESULT welcome window gone:", "puts you in control" not in obs.text, flush=True)
    d.close()
elif BUG == "lespas-105-web":
    d = app.make_driver("web", "/", signed_out=True)
    d.open()
    d._page.on("response", lambda r: print("RESULT", r.request.method, r.status, r.url[-90:], flush=True) if r.request.method in ("PUT", "MKCOL", "SEARCH") else None)
    do(d, "type", "account name|username", "tester", "textbox", wait=0)
    do(d, "type", "^password", password, "textbox", wait=0)
    do(d, "click", "^log in$", role="button", wait=6)
    d._page.goto(app.service.server.url + "/apps/photos/albums"); time.sleep(5)
    show("albums", d.observe())
    do(d, "click", "new album|create", wait=3)
    do(d, "type", ".*(name|title).*", "Album x1", "textbox", wait=1)
    do(d, "click", "add photos|create", role="button", last=True, wait=5)
    show("album", d.observe())
    if not any(e.name.startswith("Add to") for e in d.observe().elements):
        do(d, "click", "add photos", wait=4)
    do(d, "click", "^add$", role="button", wait=15)
    show("uploaded", d.observe()); d._page.screenshot(path=str(OUT / "uploaded.png"))
    print("RESULT upload failures:", d.app_log().count("Failed uploading"), flush=True)
    import urllib.request
    def stored():
        print("RESULT stored:", urllib.request.urlopen("http://127.0.0.1:13405/pictures").read().decode()[:700], flush=True)
    stored()
    print("RESULT log:", d.app_log()[-1500:].replace("\n", " / "), flush=True)
    do(d, "click", "close modal", wait=2)
    do(d, "click", "add photos", wait=8)
    show("picker-again", d.observe()); d._page.screenshot(path=str(OUT / "picker-again.png"))
    print("RESULT picker empty after reopening:", "no photos or videos yet" in " ".join(d._page.locator("[role=dialog]").all_inner_texts()), flush=True)
    d._page.reload(); time.sleep(5)
    do(d, "click", "add photos", wait=8)
    show("picker-reloaded", d.observe()); d._page.screenshot(path=str(OUT / "picker-reloaded.png"))
    print("RESULT picker empty after a reload:", "no photos or videos yet" in " ".join(d._page.locator("[role=dialog]").all_inner_texts()), flush=True)
    d.close()
elif BUG in ("waterfly-413", "waterfly-779"):
    d = app.make_driver("web", "/", signed_out=True)
    d.open(); show("login", d.observe())
    do(d, "type", "mail", "tester@example.test", "textbox", wait=0)
    do(d, "type", "password", password, "textbox", wait=0)
    do(d, "click", "^sign in$", role="button", wait=5)
    show("home", d.observe())
    d._page.goto(app.service.server.url + "/transactions/create/withdrawal"); time.sleep(6)
    obs = d.observe(); show("form", obs); d._page.screenshot(path=str(OUT / "form.png"))
    print("RESULT tour over the form:", d._page.locator(".introjs-overlay").count(), any(e.name == "Skip" for e in obs.elements), flush=True)
    d.close()
elif BUG == "openhab-3530":
    d = app.make_driver("web", app.service.web.start_path, signed_out=True)
    d.open(); time.sleep(5)
    show("start", d.observe()); d._page.screenshot(path=str(OUT / "start.png"))
    do(d, "click", "^Parity$", wait=4)
    obs = d.observe(); show("sitemap", obs)
    print("RESULT sitemap opened without an account:", "Test Item" in obs.text + " ".join(e.name for e in obs.elements), flush=True)
    d.close()
elif BUG == "woocommerce-13399":
    d = app.make_driver("web", "/", signed_out=True)
    d.open()
    d._page.goto(app.service.server.url + "/wp-login.php"); time.sleep(2)
    do(d, "type", "username", "tester", "textbox", wait=0)
    do(d, "type", "^password", password, "textbox", wait=0)
    do(d, "click", "^log in$", role="button", wait=5)
    d._page.goto(app.service.server.url + "/wp-admin/admin.php?page=wc-orders&action=new"); time.sleep(5)
    show("order", d.observe())
    do(d, "type", "customer_user", "Mara", "textbox", wait=4)
    obs = d.observe(); show("typed", obs); d._page.screenshot(path=str(OUT / "typed.png"))
    print("RESULT customer found:", any("Mara" in e.name and e.role == "option" for e in obs.elements), [(e.role, e.name) for e in obs.elements if "Mara" in e.name + (e.value or "")], flush=True)
    d.close()
elif BUG == "thunderbird-11348":
    d = app.make_driver("web", "/", signed_out=True)
    d.open()
    do(d, "type", "username", "tester@example.test", "textbox", wait=0)
    do(d, "type", "^password", password, "textbox", wait=0)
    do(d, "click", "^login$", role="button", wait=5)
    for name in ("^To$", "^$"):
        do(d, "click", "^compose$", wait=5)
        print("LINES", [e.describe() for e in d.observe().elements if e.role == "combobox"], flush=True)
        do(d, "type", name, "tester@example.test", "combobox", wait=2)
        do(d, "type", "^subject$", "x1", "textbox", wait=1)
        obs = d.observe(); show("typed" + str(len(name)), obs); d._page.screenshot(path=str(OUT / f"typed{len(name)}.png"))
        print("RESULT recipient after typing into", name, d._page.evaluate("() => [document.querySelector('#_to').value, [...document.querySelectorAll('.recipient .email, .recipient .name')].map(e => e.textContent)]"), flush=True)
        d._page.on("dialog", lambda x: x.accept())
        d._page.goto(app.service.server.url); time.sleep(3)
    d.close()
elif BUG in ("piwigo-166",):
    from parity.drivers.android_agent import LinkError
    app.prepare_device()
    d = app.make_driver("android", "/", signed_out=True)
    d.clear_app_data()
    d.isolate(setup=True, combined=True)
    d.open()
    print("helper", d.use_agent(), d.agent_note, flush=True)
    print("RESULT store switched off:", "vending" not in d._adb.shell("pm list packages -e com.android.vending", check=False), flush=True)
    time.sleep(4)

    def shot(name):
        (OUT / f"{name}.png").write_bytes(d._adb.run_bytes("exec-out", "screencap", "-p", timeout=60))

    def check(name, wanted):
        """What the field really holds, against what was typed; a hidden text is told by its length only."""
        for e in d.observe().elements:
            if e.role == "textbox":
                value = e.value or ""
                print("  field", repr(e.name[:40]), "holds the text:", wanted in value, "length", len(value), "wanted", len(wanted), flush=True)

    show("start", d.observe())
    if BUG == "paperless-mobile-120":
        for turn in range(4):
            obs = d.observe()
            if any(e.role == "textbox" for e in obs.elements): break
            print("  way", [(e.role, e.name) for e in obs.elements], flush=True)
            hits = [e for e in obs.elements if re.search("skip|next|start|login|connect|done|continue", e.name, re.I)] or list(obs.elements)
            d.act(Action("click", "on", element=hits[-1].id), obs); time.sleep(3); show(f"on-{turn}", d.observe())
        for turn in range(4):
            do(d, "type", ".*", "http://10.0.2.2:12908", "textbox", wait=1)
            if turn % 2:  # the keyboard opens again after the screen was read, as it did in the run
                obs = d.observe()
                field = next(e for e in obs.elements if e.role == "textbox")
                box = field.bounds
                d._link.tap((box[0] + box[2]) // 2, (box[1] + box[3]) // 2); time.sleep(2)
            else:
                obs = d.observe()
            print("  keyboard shows before the tap:", d._link.where()[1], flush=True)
            hits = [e for e in obs.elements if re.search("test connection|continue", e.name, re.I)]
            print("  before", turn, [(e.role, e.name, e.value, e.bounds) for e in obs.elements], flush=True); shot(f"before-{turn}")
            if not hits: continue
            d.act(Action("click", "test", element=hits[0].id), obs); time.sleep(4)
            now = d.observe(); show(f"tested-{turn}", now); shot(f"tested-{turn}")
            values = [e.value for e in now.elements if e.role == "textbox"]
            print("RESULT", turn, "address unchanged:", all("12908" in (v or "") and "," not in (v or "") for v in values), values, flush=True)
    elif BUG == "piwigo-166":
        for i, text in enumerate(("10.0.2.2:17450", "tester", password)):
            obs = d.observe(); boxes = [e for e in obs.elements if e.role == "textbox"]
            d.act(Action("type", "field", element=boxes[i].id, text=text), obs); time.sleep(1.5)
        do(d, "click", "https:// http", wait=2)
        obs = d.observe(); shot("filled")
        print("LINES", [e.describe() for e in obs.elements if e.role == "textbox" or "http" in e.name], flush=True)
        do(d, "click", "^login$", wait=8)
        show("login", d.observe()); shot("login")
        print("RESULT signed in:", not any(e.role == "textbox" for e in d.observe().elements), flush=True)
        print("SERVER", subprocess.run("docker logs $(docker ps -qf name=piwigo-166 | head -1) 2>&1 | tail -15", shell=True, capture_output=True, text=True).stdout[-1800:], flush=True)
    else:
        for turn in range(9):
            obs = d.observe(); show(f"way-{turn}", obs)
            hit = next((e for w in ("^fever", "add accounts", "^accounts", "^settings$", "agree|accept|continue|start|got it|ok", "allow") for e in obs.elements if re.search(w, e.name, re.I)), None)
            if any(e.role == "textbox" for e in obs.elements) or hit is None: break
            d.act(Action("click", "on", element=hit.id), obs); time.sleep(3)
        for i, text in enumerate(("http://10.0.2.2:12850/api/fever.php", "tester", password)):
            obs = d.observe(); boxes = [e for e in obs.elements if e.role == "textbox"]
            d.act(Action("type", "field", element=boxes[i].id, text=text), obs); time.sleep(1.5)
        show("filled", d.observe())
        do(d, "click", "^add$", wait=12)
        show("added", d.observe()); shot("added")
        print("RESULT account added:", not any(e.role == "textbox" for e in d.observe().elements), flush=True)
    d.close()
elif BUG in WAY:
    app.prepare_device()
    d = app.make_driver("android", "/", signed_out=True)
    d.clear_app_data(); d.isolate(setup=False, combined=True); d.open()
    print("helper", d.use_agent(), d.agent_note, flush=True)

    def shot(name):
        (OUT / f"{name}.png").write_bytes(d._adb.run_bytes("exec-out", "screencap", "-p", timeout=60))

    def step(n, kind, role, name, nth, text, submit=False):
        for turn in range(10):
            obs = d.observe()
            hits = [e for e in obs.elements if e.role == role and (e.name or "") == name]
            if role is None or len(hits) > nth: break
            time.sleep(1.5)
        if role is not None and len(hits) <= nth:
            print("keyboard", d._link and d._link.where(), flush=True); show(f"{n}-missing", obs); shot(f"{n}-missing"); print("RESULT step", n, "not found:", name, flush=True); d.close(); raise SystemExit(1)
        text = password if text == "<<password>>" else text
        d.act(Action(kind, "replay", element=hits[nth].id if role else None, text=text, submit=submit), obs)
        print("did", n, kind, name[:50], flush=True); time.sleep(1.5)

    if BUG == "lespas-105":  # the page of the server is read at once now: no tap on the web view, no Enter before the password
        way = WAY[BUG]; WAY[BUG] = way[:4] + [way[5], way[8], way[9]] + way[10:]
    if BUG == "paperless-mobile-120":
        WAY[BUG].append(["click", "button", "Upload a document from this device", 0, None])
    for n, (kind, role, name, nth, text) in enumerate(WAY[BUG], 1):
        step(n, kind, role, name, nth, text)
    shot("replayed")
    if BUG == "lespas-105":
        show("dialog", d.observe())
        step("enter", "type", "textbox", "name textinputedittext", 0, "Album x1", True)
        time.sleep(8); show("after-enter", d.observe()); shot("after-enter")
        print("RESULT dialog confirmed with Enter:", not any("textinput" in e.name for e in d.observe().elements), flush=True)
    elif BUG == "readyou-398":
        time.sleep(4); crash = d.crash_report()
        print("RESULT crashed:", bool(crash), flush=True)
        if crash:
            d.reopen_after_crash(); time.sleep(3)
        obs = d.observe(); show("opened", obs); shot("opened")
        print("RESULT app open again:", obs.location, "crash left:", bool(d.crash_report()), flush=True)
        time.sleep(25); show("later", d.observe()); shot("later")
    else:
        show("picker", d.observe())
        step("menu", "click", "button", next((e.name for e in d.observe().elements if e.role == "button" and re.search("root|menu|drawer", e.name, re.I)), ""), 0, None)
        obs = d.observe(); show("drawer", obs); shot("drawer")
        drive = [e for e in obs.elements if "drive" in e.name.lower()]
        print("RESULT drive in the list:", [(e.role, e.name) for e in drive], flush=True)
        if drive:
            d.act(Action("click", "drive", element=drive[-1].id), obs); time.sleep(2)
            obs = d.observe(); show("after-drive", obs); shot("after-drive")
            print("RESULT after Drive:", obs.location, "| told:", d.left_app, flush=True)
    d.close()
else:
    app.prepare_device()
    d = app.make_driver("android", "/", signed_out=True)
    d.clear_app_data()
    d.isolate(setup=True, combined=True)
    d.open()
    print("helper", d.use_agent(), d.agent_note, flush=True)

    def windows(name):
        """Every window of the phone, read with Android's own command, and the picture."""
        link, d._link = d._link, None
        if link:
            link.stop()
        raw = d._adb.run("exec-out", "uiautomator", "dump", "--windows", "/dev/tty", timeout=60, check=False)
        (OUT / f"{name}.xml").write_text(raw.replace(password, "SECRET"), encoding="utf-8")
        (OUT / f"{name}.png").write_bytes(d._adb.run_bytes("exec-out", "screencap", "-p", timeout=60))
        print(f"   {name}: windows {raw.count('<window')}, rows with Mira:", sorted(set(re.findall(r'(?:text|content-desc)="([^"]*[Mm]ira[^"]*)"', raw))), flush=True)
        d.use_agent()

    show("start", d.observe())
    do(d, "click", "get started", wait=3)
    do(d, "click", "^other|custom", wait=3)
    do(d, "type", ".", "http://10.0.2.2:16330", "textbox", wait=1)
    do(d, "click", "^continue|^connect", wait=5)
    show("server", d.observe())
    do(d, "click", "^sign in", wait=5)
    do(d, "type", "username|email", "tester", "textbox", wait=1)
    do(d, "type", "password", password, "textbox", wait=1)
    do(d, "click", "^sign in", wait=12)
    show("home", d.observe())
    do(d, "click", "^rooms", wait=3)
    do(d, "click", "harbour crew", wait=5)
    # the tool as it is now: an "@" typed by the agent, the name chosen from the list, the message sent
    for text in ("@Mira Holm", "@Mira"):
        do(d, "type", "message", text, "textbox", wait=1)
        print("RESULT typed", repr(text), "list shown:", sum(e.name == "Mira Holm" for e in d.observe().elements), d.typed_check, "| told:", d.left_app, flush=True)
    do(d, "type", "message", "Hi @Mira", "textbox", wait=1)
    obs = d.observe(); show("typed", obs)
    print("RESULT list shown:", any(e.name == "Mira Holm" for e in obs.elements), d.typed_check, flush=True)
    do(d, "click", "^Mira Holm$", wait=1)
    show("chosen", d.observe())
    do(d, "click", "^send$", role="button", wait=4)
    show("sent", d.observe())
    d.close()
